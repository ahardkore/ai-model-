"""Optional PyTorch trainer for modern Grove dialogue exports."""
import argparse
import hashlib
from itertools import islice
import json
import math
from pathlib import Path
from time import monotonic
import numpy as np
import torch
from torch import nn
import torch.nn.functional as F
from stream_data import records, batches, windows, bucket_batches
from language import fit
from tiny import quantize
from convert import export

PRESETS={'nano':(32,2,1,64,1),'micro':(64,4,2,128,1),'lite':(128,8,4,256,2),'standard':(256,8,6,512,2),'plus':(320,10,6,512,2)}

# Width, query heads, layers, rotary context, KV heads. Actual size depends on vocabulary.
PRESETS.update({'base25':(512,8,13,2048,2),'base60':(768,12,13,2048,3),
                'base125':(1024,16,15,4096,4),'base350':(1536,24,19,4096,6),
                'base750':(2048,32,23,4096,8),'base1500':(2560,40,30,4096,10)})

class Grove(nn.Module):
    def __init__(self,size,preset,dropout=0.,tie=False):
        super().__init__()
        width,self.heads,self.layers,self.context,self.kv=PRESETS[preset]
        self.dropout=nn.Dropout(dropout)
        self.tie=tie
        self.dim=width//self.heads
        angles=torch.outer(torch.arange(self.context),10000.**(-torch.arange(0,self.dim,2)/self.dim))
        self.register_buffer('cos',angles.cos())
        self.register_buffer('sin',angles.sin())
        shapes={'E':(size,width),'O':(width,size)}
        for i in range(self.layers):
            for name in 'QKVFUG':
                cols={'K':self.kv*self.dim,'V':self.kv*self.dim,'F':width*2,'U':width*2}.get(name,width)
                shapes[name+str(i or '')]=(width*2 if name=='G' else width,cols)
        if tie:
            del shapes['O']
        self.w=nn.ParameterDict({name:nn.Parameter(torch.randn(a,b)*(.25 if name=='E' else a**-.5))
                                 for name,(a,b) in shapes.items()})

    def rotate(self,x):
        n=x.size(2)
        c,s=self.cos[:n].to(x.dtype),self.sin[:n].to(x.dtype)
        a,b=x[...,::2],x[...,1::2]
        return torch.stack((a*c-b*s,a*s+b*c),dim=-1).flatten(-2)

    def forward(self,ids):
        x=self.w['E'][ids]
        batch,n,width=x.shape
        for i in range(self.layers):
            suffix=str(i or '')
            x=x*torch.rsqrt(x.square().mean(-1,keepdim=True)+1e-5)
            q,k,v=[(x@self.w[key+suffix]).reshape(batch,n,-1,self.dim).transpose(1,2) for key in 'QKV']
            q,k=self.rotate(q),self.rotate(k)
            repeats=self.heads//self.kv
            attended=F.scaled_dot_product_attention(q,k.repeat_interleave(repeats,1),v.repeat_interleave(repeats,1),is_causal=True)
            h=x+self.dropout(attended.transpose(1,2).reshape(batch,n,width))
            x=h+self.dropout((F.silu(h@self.w['F'+suffix])*(h@self.w['U'+suffix]))@self.w['G'+suffix])
        return x@(self.w['E'].T if self.tie else self.w['O'])

    def snapshot(self,vocab,pairs):
        result=dict(chars=np.array(vocab),pairs=np.array(pairs,dtype=int).reshape(-1,2),heads=np.array(self.heads),
                    P=np.empty((self.context,0),dtype='f'),**{k:p.detach().cpu().numpy().copy() for k,p in self.w.items()})
        if self.tie:
            result['O']=result['E'].T.copy()
        return result


def load_teacher(path,device,context):
    from dialogue import chat_mode
    from tiny import load_model
    params=load_model(path)
    vocab=params.pop('chars').tolist()
    pairs=params.pop('pairs').tolist()
    heads=int(params.pop('heads'))
    table=params.pop('P')
    width=params['E'].shape[1]
    layers=sum(k.startswith('Q') for k in params)
    kv=params['K'].shape[1]*heads//width
    if not chat_mode(vocab) or table.size or 'U' not in params or len(table)<context:
        raise ValueError('Expected a modern rotary dialogue teacher with sufficient context')
    preset=next((key for key,shape in PRESETS.items() if shape==(width,heads,layers,len(table),kv)),None)
    if not preset:
        raise ValueError('Teacher must match a Grove accelerated preset')
    net=Grove(len(vocab),preset)
    net.w.load_state_dict({k:torch.as_tensor(v) for k,v in params.items()})
    return net.to(device).requires_grad_(False).eval(),vocab,pairs


def distillation(logits,teacher_logits,labels,temperature):
    # Padding and user tokens must not contribute to either objective.
    target=labels!=-100
    log_student=F.log_softmax(logits[target].float()/temperature,dim=-1)
    probabilities=F.softmax(teacher_logits[target].float()/temperature,dim=-1)
    return F.kl_div(log_student,probabilities,reduction='sum')*temperature**2


def epoch(model,source,device,optimizer=None,accumulate=1,amp=False,teacher=None,mix=.5,temperature=2.):
    training=optimizer is not None
    model.train(training)
    loss_sum=tokens=0
    with torch.set_grad_enabled(training):
        while group:=list(islice(source,accumulate)):
            count=sum(np.count_nonzero(y!=-100) for x,y in group)
            if training:
                optimizer.zero_grad(set_to_none=True)
            for x,y in group:
                with torch.autocast(device_type=device.type,dtype=torch.bfloat16,enabled=amp):
                    inputs=torch.as_tensor(x,device=device)
                    labels=torch.as_tensor(y,device=device)
                    logits=model(inputs)
                    loss=F.cross_entropy(logits.flatten(0,1),labels.flatten(),reduction='sum')
                    if teacher is not None and training:
                        with torch.no_grad():
                            targets=teacher(inputs)
                        loss=(1-mix)*loss+mix*distillation(logits,targets,labels,temperature)
                if training:
                    (loss/count).backward()
                loss_sum+=loss.detach().item()
            tokens+=count
            if training:
                nn.utils.clip_grad_norm_(model.parameters(),1.,error_if_nonfinite=True)
                optimizer.step()
    if not tokens:
        raise ValueError('No usable responses in dataset')
    return loss_sum/tokens


def fingerprint(path):
    digest=hashlib.sha256()
    for row in records(path):
        data=row.encode()
        digest.update(len(data).to_bytes(8,'little'))
        digest.update(data)
    return digest.hexdigest()


def run(args):
    torch.manual_seed(args.seed)
    torch.set_num_threads(args.threads)
    device=torch.device(args.device)
    if args.amp and (device.type!='cuda' or not torch.cuda.is_bf16_supported()):
        raise ValueError('--amp needs a BF16-capable CUDA device')
    if args.train.resolve().is_relative_to(args.validation.resolve()) or args.validation.resolve().is_relative_to(args.train.resolve()):
        raise ValueError('Use a separate validation file or directory outside training')
    # Fit only on a bounded prefix; the byte alphabet covers later unseen text.
    sample=[]
    remaining=16384
    for row in records(args.train):
        sample.append(row[:remaining])
        remaining-=len(sample[-1])
        if not remaining:
            break
    vocab,pairs,_=fit(''.join(sample),args.merges,chat=True)
    teacher=None
    if getattr(args,'teacher',None):
        teacher,vocab,pairs=load_teacher(args.teacher,device,PRESETS[args.preset][3])
    model=Grove(len(vocab),args.preset,args.dropout,args.tie).to(device)
    optimizer=torch.optim.AdamW(model.parameters(),lr=args.lr)
    args.output.mkdir(parents=True,exist_ok=args.resume)
    signature={k:v for k,v in vars(args).items() if k not in ('resume','output','train','validation')}
    if teacher is not None:
        with args.teacher.open('rb') as src:
            signature['teacher']=hashlib.file_digest(src,'sha256').hexdigest()
    else:
        for key in ('teacher','mix','temperature'):
            signature.pop(key,None)
    signature.update(train=fingerprint(args.train),validation=fingerprint(args.validation))
    checkpoint=args.output/'state.pt'
    stale=0
    best=math.inf
    log=[]
    if args.resume:
        saved=torch.load(checkpoint,map_location='cpu',weights_only=True)
        if signature!=saved['signature']:
            raise ValueError('Checkpoint settings or dataset changed')
        model.load_state_dict(saved['model'])
        optimizer.load_state_dict(saved['optimizer'])
        torch.set_rng_state(saved['rng'])
        if device.type=='cuda':
            torch.cuda.set_rng_state(saved['cuda'])
        best,log,stale=saved['best'],saved['log'],saved['stale']
        del saved
    start=monotonic()
    initial=len(log)
    cached=getattr(args,'bucket',False)
    if cached:
        train_rows=list(windows(args.train,vocab,pairs,model.context))
        val_rows=list(windows(args.validation,vocab,pairs,model.context))
    for i in range(initial,args.epochs):
        if args.patience and stale>=args.patience:
            break
        rate=args.lr
        if args.decay:
            rate*=.1+.9*(1+math.cos(math.pi*i/max(1,args.epochs-1)))/2
        for group in optimizer.param_groups:
            group['lr']=rate
        settings=(vocab,pairs,model.context,args.batch)
        if cached:
            train_source=bucket_batches(train_rows,args.batch,args.seed+i)
            val_source=bucket_batches(val_rows,args.batch,args.seed)
        else:
            train_source=batches(args.train,*settings,seed=args.seed+i,buffer=args.buffer)
            val_source=batches(args.validation,*settings)
        train=epoch(model,train_source,device,optimizer,args.accumulate,args.amp,teacher,
                    getattr(args,'mix',.5),getattr(args,'temperature',2.))
        val=epoch(model,val_source,device)
        if not math.isfinite(val):
            raise ValueError('Non-finite validation loss')
        log.append(dict(epoch=i+1,train=train,validation=val,rate=rate))
        if val<best:
            best=val
            stale=0
            np.savez(args.output/'pending.npz',**model.snapshot(vocab,pairs))
            (args.output/'pending.npz').replace(args.output/'best.npz')
        else:
            stale+=1
        if args.checkpoint:
            tmp=checkpoint.with_suffix('.partial')
            torch.save(dict(model=model.state_dict(),optimizer=optimizer.state_dict(),rng=torch.get_rng_state(),
                            cuda=torch.cuda.get_rng_state() if device.type=='cuda' else None,
                            signature=signature,log=log,stale=stale,best=best),tmp)
            tmp.replace(checkpoint)
        eta=(monotonic()-start)/(i+1-initial)*(args.epochs-i-1)
        if i==0 or (i+1)%5==0 or i+1==args.epochs:
            print(f'epoch {i+1}: train {train:.4f} validation {val:.4f} ETA {eta:.1f}s',flush=True)
    with np.load(args.output/'best.npz',allow_pickle=False) as saved:
        np.savez(args.output/'compact.npz',**quantize(dict(saved)))
    with (args.output/'model.grove').open('wb') as out:
        export(args.output/'compact.npz',out)
    report=dict(config=vars(args),signature=signature,early_stop=len(log)<args.epochs,torch=torch.__version__,parameters=sum(p.numel() for p in model.parameters()),
                best_epoch=min(log,key=lambda row:row['validation'])['epoch'],history=log)
    (args.output/'training.json').write_text(json.dumps(report,indent=2,default=str)+'\n')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for option in ('train','validation','output'):
        parser.add_argument(option,type=Path)
    parser.add_argument('--preset',choices=PRESETS,default='nano')
    for name,value in dict(epochs=20,batch=16,accumulate=1,buffer=256,threads=1,seed=42,merges=64).items():
        parser.add_argument('--'+name,type=int,default=value)
    parser.add_argument('--lr',type=float,default=.003)
    parser.add_argument('--device',choices=('cpu','cuda'),default='cpu')
    parser.add_argument('--amp',action='store_true')
    parser.add_argument('--decay',action='store_true',help='Cosine decay to 10 percent of initial rate')
    parser.add_argument('--dropout',type=float,default=0.)
    parser.add_argument('--patience',type=int,default=0,help='Stop after N epochs without validation improvement')
    parser.add_argument('--tie',action='store_true',help='Share input and output embedding weights')
    parser.add_argument('--checkpoint',action='store_true',help='Save epoch boundaries in output/state.pt')
    parser.add_argument('--resume',action='store_true',help='Resume an interrupted --checkpoint run')
    parser.add_argument('--bucket',action='store_true',help='Cache encoded windows in RAM and group by length')
    parser.add_argument('--teacher',type=Path,help='Frozen compatible accelerated Grove NPZ, inherits its tokenizer')
    parser.add_argument('--mix',type=float,default=.5,help='Distillation fraction')
    parser.add_argument('--temperature',type=float,default=2.)
    args=parser.parse_args()
    if not 0<=args.mix<=1 or not math.isfinite(args.temperature) or args.temperature<=0:
        parser.error('Need mix in [0,1] and positive temperature')
    if args.resume:
        args.checkpoint=True
    if not 0<=args.dropout<1 or args.patience<0:
        parser.error('Dropout must be in [0,1) and patience nonnegative')
    if min(args.epochs,args.batch,args.accumulate,args.buffer,args.threads)<1 or args.merges<0 or not math.isfinite(args.lr) or args.lr<=0:
        parser.error('Invalid training parameters')
    run(args)
