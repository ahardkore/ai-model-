"""Build the synthetic ONNX models used by the wake-word runtime test.

These are NOT openWakeWord models and detect nothing. They have the same
input and output shapes as the real feature and wake-word models, and fixed
scores, so the real onnxruntime and openWakeWord code path can be exercised
without any licensed model:

    synthetic_melspectrogram.onnx  int16-scale audio [1,N] -> [1,1,N/32,32]
    synthetic_embedding.onnx       [B,76,32,1] -> [B,96] (a slice of the input)
    synthetic_always.onnx          [1,16,96] -> [1,1], score about 0.9975
    synthetic_never.onnx           [1,16,96] -> [1,1], score about 0.0025

The .onnx files are committed, so the tests do not need this step. To rebuild,
with the onnx package installed (Grove does not depend on it):

    python tests/fixtures/wake_word/build_fixtures.py
"""
import os

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper

HERE = os.path.dirname(os.path.abspath(__file__))


def _model(nodes, inputs, outputs, initializers=()):
    graph = helper.make_graph(nodes, 'synthetic', inputs, outputs, list(initializers))
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid('', 13)])
    model.ir_version = 8
    onnx.checker.check_model(model)
    return model


def _save(model, name):
    onnx.save(model, os.path.join(HERE, name))


def build():
    shape_in = numpy_helper.from_array(np.array([1, 1, -1, 32], dtype=np.int64), 'shape')
    _save(_model(
        [helper.make_node('Reshape', ['input', 'shape'], ['output'])],
        [helper.make_tensor_value_info('input', TensorProto.FLOAT, [1, 'samples'])],
        [helper.make_tensor_value_info('output', TensorProto.FLOAT, [1, 1, 'frames', 32])],
        [shape_in]), 'synthetic_melspectrogram.onnx')

    starts = numpy_helper.from_array(np.array([0], dtype=np.int64), 'starts')
    ends = numpy_helper.from_array(np.array([96], dtype=np.int64), 'ends')
    axes = numpy_helper.from_array(np.array([1], dtype=np.int64), 'axes')
    _save(_model(
        [helper.make_node('Flatten', ['input_1'], ['flat'], axis=1),
         helper.make_node('Slice', ['flat', 'starts', 'ends', 'axes'], ['output'])],
        [helper.make_tensor_value_info('input_1', TensorProto.FLOAT, ['batch', 76, 32, 1])],
        [helper.make_tensor_value_info('output', TensorProto.FLOAT, ['batch', 96])],
        [starts, ends, axes]), 'synthetic_embedding.onnx')

    for name, bias in (('synthetic_always.onnx', 6.0), ('synthetic_never.onnx', -6.0)):
        w = numpy_helper.from_array(np.zeros((1536, 1), dtype=np.float32), 'W')
        b = numpy_helper.from_array(np.array([bias], dtype=np.float32), 'B')
        _save(_model(
            [helper.make_node('Flatten', ['x'], ['flat'], axis=1),
             helper.make_node('Gemm', ['flat', 'W', 'B'], ['logit']),
             helper.make_node('Sigmoid', ['logit'], ['score'])],
            [helper.make_tensor_value_info('x', TensorProto.FLOAT, [1, 16, 96])],
            [helper.make_tensor_value_info('score', TensorProto.FLOAT, [1, 1])],
            [w, b]), name)


if __name__ == '__main__':
    build()
    for name in sorted(os.listdir(HERE)):
        if name.endswith('.onnx'):
            print(name, os.path.getsize(os.path.join(HERE, name)), 'bytes')
