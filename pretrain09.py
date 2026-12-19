"""Causal text pretraining and chat continuation with optional torchrun DDP."""

import argparse, hashlib, json, os, math
from pathlib import Path
import numpy as np
import torch
import torch.distributed as dist
import torch.nn.functional as F
from accelerate_grove import Grove, PRESETS
from tokenizer09 import fit, Encoder
from dialogue import END, format_records, response_mask
from convert import export


def lines(path, chat):
    with path.open(encoding="utf8") as stream:
        for line in stream:
            if not line.strip():
                continue
            if chat:
                yield format_records(line)
            else:
                yield line.translate({29: 32, 30: 32, 31: 32}).strip() + END


def blocks(path, encoder, length, chat):
    pending = []
    targets = []
    for line in lines(path, chat):
        ids = encoder(line)
        pending.extend(ids)
        targets.extend(np.where(response_mask(ids), ids, -100).tolist() if chat else ids)
        while len(pending) > length:
            yield pending[: length + 1], targets[: length + 1]
            pending = pending[length:]
            targets = targets[length:]
    if len(pending) > 1:
        yield pending, targets


def batches(path, encoder, args, rank, world):
    # Rank slices of identical global batches; one-step overlap for next-token targets.
    size = args.batch * world
    group = []
    for ids in blocks(path, encoder, args.length, args.chat):
        group.append(ids)
        if len(group) == size:
            yield batch(group, rank, world, args)
            group = []
    if group:
        yield batch(group, rank, world, args)


def batch(group, rank, world, args):
    n = max(len(ids) for ids, _ in group) - 1
    x = np.zeros((args.batch, n), dtype="int64")
    y = np.full_like(x, -100)
    for i, (ids, labels) in enumerate(group[rank::world]):
        a = np.asarray(ids)
        x[i, : len(a) - 1] = a[:-1]
        y[i, : len(a) - 1] = labels[1:]
    return torch.from_numpy(x), torch.from_numpy(y)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def run(args):
    world = int(os.getenv("WORLD_SIZE", "1"))
    rank = int(os.getenv("RANK", "0"))
    torch.set_num_threads(args.threads)
    torch.manual_seed(args.seed)
    device = torch.device("cpu")
    if args.cuda:
        torch.cuda.set_device(int(os.getenv("LOCAL_RANK", "0")))
        device = torch.device("cuda", torch.cuda.current_device())
    if world > 1:
        dist.init_process_group("nccl" if args.cuda else "gloo")
    if args.train.resolve() == args.valid.resolve() or digest(args.train) == digest(args.valid):
        raise ValueError("Use a separate validation corpus")
    if args.length > PRESETS[args.preset][3]:
        raise ValueError("Block exceeds rotary context")
    config = {
        k: v
        for k, v in vars(args).items()
        if k not in ("output", "base", "train", "valid", "resume")
    }
    config.update(
        train=digest(args.train),
        valid=digest(args.valid),
        world=world,
        base=digest(args.base) if args.base else None,
    )
    if rank == 0:
        args.output.mkdir(parents=True, exist_ok=args.resume)
    if world > 1:
        dist.barrier()
    state = args.output / "state.pt"
    saved = None
    if args.resume or args.base:
        saved = torch.load(
            state if args.resume else args.base, weights_only=True, map_location="cpu"
        )
        if args.resume and saved["config"] != config:
            raise ValueError("Data or configuration changed")
        if saved["config"]["preset"] != args.preset:
            raise ValueError("Base architecture mismatch")
        vocab, pairs = saved["vocab"], saved["pairs"]
    else:
        sample = []
        remaining = args.sample
        for line in lines(args.train, args.chat):
            sample.append(line[:remaining])
            remaining -= len(sample[-1])
            if remaining == 0:
                break
        vocab, pairs = fit(sample, args.merges)
    encoder = Encoder(pairs)
    network = Grove(len(vocab), args.preset, tie=True).to(device)
    if saved:
        network.load_state_dict(saved["model"])
    else:
        torch.nn.init.normal_(network.w["E"], std=0.02)
    model = (
        network
        if world == 1
        else torch.nn.parallel.DistributedDataParallel(
            network, device_ids=[device.index] if args.cuda else None
        )
    )
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, foreach=False)
    history = []
    if args.resume:
        opt.load_state_dict(saved["optimizer"])
        history = saved["history"]
    del saved

    def reduce(tensor):
        if world > 1:
            dist.all_reduce(tensor)
        return tensor

    def phase(path, training):
        model.train(training)
        loss_sum = 0
        total = 0
        norms = []
        for x, y in batches(path, encoder, args, rank, world):
            x = x.to(device)
            y = y.to(device)
            count = reduce((y != -100).sum()).item()
            if not count:
                continue
            if training:
                opt.zero_grad(set_to_none=True)
            with torch.set_grad_enabled(training), torch.autocast(
                device.type, dtype=torch.bfloat16, enabled=args.amp
            ):
                logits = model(x)
                loss = F.cross_entropy(logits.flatten(0, 1), y.flatten(), reduction="sum")
            if training:
                (loss * (world / count)).backward()
                norms.append(
                    float(
                        torch.nn.utils.clip_grad_norm_(
                            model.parameters(), 1.0, error_if_nonfinite=True
                        )
                    )
                )
                opt.step()
            loss_sum += reduce(loss.detach()).item()
            total += count
        if not total or not math.isfinite(loss_sum):
            raise ValueError("Empty or nonfinite epoch")
        return dict(loss=loss_sum / total, tokens=total, gradient_max=max(norms, default=None))

    for epoch in range(len(history), args.epochs):
        train = phase(args.train, True)
        valid = phase(args.valid, False)
        history.append(dict(train=train, valid=valid))
        if rank == 0:
            print(history[-1], flush=True)
            torch.save(
                dict(
                    config=config,
                    vocab=vocab,
                    pairs=pairs,
                    model=network.state_dict(),
                    optimizer=opt.state_dict(),
                    history=history,
                ),
                args.output / "next.partial",
            )
            (args.output / "next.partial").replace(state)
            if valid["loss"] == min(row["valid"]["loss"] for row in history):
                np.savez(args.output / "best.npz", **network.snapshot(vocab, pairs))
    if world > 1:
        dist.destroy_process_group()
    if rank == 0:
        report = dict(
            config=config,
            history=history,
            parameters=sum(p.numel() for p in network.parameters()),
            vocab=len(vocab),
        )
        for bits in (8, 4):
            path = args.output / f"int{bits}.grove"
            with path.open("wb") as f:
                export(args.output / "best.npz", f, int4=bits == 4)
            report[f"int{bits}_bytes"] = path.stat().st_size
        (args.output / "run.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("train", "valid", "output"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--base", type=Path)
    parser.add_argument("--preset", choices=PRESETS, default="lite")
    for key, val in dict(
        epochs=1, threads=2, batch=4, length=128, merges=1024, sample=200000, seed=909
    ).items():
        parser.add_argument("--" + key, type=int, default=val)
    for key in ("cuda", "amp", "resume", "chat"):
        parser.add_argument("--" + key, action="store_true")
    parser.add_argument("--lr", type=float, default=0.0003)
    args = parser.parse_args()
    if (
        min(args.epochs, args.batch, args.length, args.threads, args.sample, args.lr) <= 0
        or args.merges < 0
    ):
        parser.error("Invalid training settings")
    run(args)
