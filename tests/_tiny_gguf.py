"""Tiny random-weight llama-architecture GGUF for engine tests. Plumbing only, not a quality model.

Needs the ``gguf`` package. Used by tests/test_gguf_speculation.py.
"""
import sys
import numpy as np
import gguf

def write(path, seed, n_embd=64, n_layer=2, n_head=4, n_ff=128, ctx=512):
    rng = np.random.default_rng(seed)
    specials = ['<unk>', '<s>', '</s>']
    bytes_ = ['<0x%02X>' % i for i in range(256)]
    tokens = specials + bytes_
    n_vocab = len(tokens)
    types = [2, 3, 3] + [6] * 256
    w = gguf.GGUFWriter(path, 'llama')
    w.add_context_length(ctx)
    w.add_embedding_length(n_embd)
    w.add_block_count(n_layer)
    w.add_feed_forward_length(n_ff)
    w.add_head_count(n_head)
    w.add_head_count_kv(n_head)
    w.add_rope_dimension_count(n_embd // n_head)
    w.add_layer_norm_rms_eps(1e-5)
    w.add_tokenizer_model('llama')
    w.add_token_list(tokens)
    w.add_token_scores([0.0] * n_vocab)
    w.add_token_types(types)
    w.add_bos_token_id(1)
    w.add_eos_token_id(2)
    w.add_unk_token_id(0)
    f = lambda *shape: (rng.standard_normal(shape) * 0.05).astype(np.float32)
    w.add_tensor('token_embd.weight', f(n_vocab, n_embd))
    w.add_tensor('output_norm.weight', np.ones(n_embd, np.float32))
    w.add_tensor('output.weight', f(n_vocab, n_embd))
    for i in range(n_layer):
        w.add_tensor(f'blk.{i}.attn_norm.weight', np.ones(n_embd, np.float32))
        for name in ('attn_q', 'attn_k', 'attn_v', 'attn_output'):
            w.add_tensor(f'blk.{i}.{name}.weight', f(n_embd, n_embd))
        w.add_tensor(f'blk.{i}.ffn_norm.weight', np.ones(n_embd, np.float32))
        w.add_tensor(f'blk.{i}.ffn_gate.weight', f(n_ff, n_embd))
        w.add_tensor(f'blk.{i}.ffn_up.weight', f(n_ff, n_embd))
        w.add_tensor(f'blk.{i}.ffn_down.weight', f(n_embd, n_ff))
    w.write_header_to_file(); w.write_kv_data_to_file(); w.write_tensors_to_file(); w.close()

if __name__ == '__main__':
    write(sys.argv[1], int(sys.argv[2]))
    print('wrote', sys.argv[1])
