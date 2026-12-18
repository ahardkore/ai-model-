"""Export Grove NPZ to little-endian, row-packed native format."""
import argparse
import struct
from pathlib import Path
import numpy as np
from dialogue import byte_mode, chat_mode
from tiny import load_model, quantize


def export(path, stream, int4=False):
    w = load_model(path)
    vocab, width = w['E'].shape
    heads = int(w.get('heads', 1))
    kv = w['K'].shape[1]*heads//width
    layers = sum(k.startswith('Q') for k in w)
    modern = 'U' in w
    rope = not w['P'].size
    pairs = w.get('pairs', [])
    byte = byte_mode(w['chars'])
    if int4 and (not chat_mode(w['chars']) or width%32):
        raise ValueError('INT4 requires chat model width divisible by 32')
    stream.write(b'GROVEC04' if int4 else b'GROVEC01' if chat_mode(w['chars']) else b'GROVEB01' if byte else b'GROVE001')
    stream.write(struct.pack('<9I', vocab, width, heads, kv, layers, len(w['P']), modern, rope, len(pairs)))
    for token in w['chars']:
        data = bytes(ord(c)-256 if ord(c)>=256 else ord(c) for c in token) if byte else token.encode('utf8')
        stream.write(struct.pack('<I', len(data)))
        stream.write(data)
    for a,b in pairs:
        stream.write(struct.pack('<II', a,b))
    for key in ('E','P'):
        stream.write(w[key].astype('<f4').tobytes())
    def projection(key, dim, cols):
        if w[key].shape != (dim,cols):
            raise ValueError(f'Invalid shape for {key}')
        if int4:
            blocks=w[key].T.reshape(-1,32)
            scale=np.max(np.abs(blocks),axis=1)/7
            codes=np.rint(blocks/np.where(scale,scale,1)[:,None]).astype('int8')+7
            stream.write(scale.astype('<f4').tobytes())
            stream.write((codes[:,::2] | codes[:,1::2]<<4).tobytes())
            return
        packed = quantize({key:w[key]})
        stream.write(struct.pack('<f', packed[key+'_scale']))
        stream.write(packed[key].T.tobytes())
    for i in range(layers):
        for key in 'QKVFG'+('U' if modern else ''):
            cols = {'K':width*kv//heads,'V':width*kv//heads,'F':2*width,'U':2*width}.get(key,width)
            projection(key+str(i or ''), width*2 if key=='G' else width, cols)
    projection('O',width,vocab)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--int4',action='store_true')
    args = parser.parse_args()
    with args.output.open('xb') as out:
        export(args.archive, out,args.int4)
