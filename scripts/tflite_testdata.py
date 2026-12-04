#!/usr/bin/env python3
"""Write a TFLite model's testdata.h: inputs for it and the results TFLite computes from them.

    scripts/tflite_testdata.py <model.tflite> <out.h> --kernel NAME [--arg-order "0 1"]
        [--seed 0] [--low L] [--high H] [--param-names "a b"] [--result-names "c"]

The counterpart of tf_testdata.py for a TFLite model, in the same format (scripts/testdata.py reads
it), so the rest of the flow is the same: bambu's testbench on these inputs (scripts/gen_bambu_tb.py),
and the check of bambu's native run against these results with model.json
(scripts/write_model_json.py).

The reference is the .tflite file itself, run with TensorFlow's TFLite interpreter: the same file
scripts/tflite_to_tosa.sh turns into the kernel, so it is the same computation with the same
weights. A .tflite file brings no inputs, so they are drawn uniformly from [--low, --high) with a fixed
--seed, one array per model input in the interpreter's order, which is @forward's.

The range defaults to what the model can take in: for an input the model quantizes first (a QUANTIZE
of it, as in a model quantized inside), the values its quantization represents, [(qmin - zp) * scale,
(qmax - zp) * scale]; otherwise [-1, 1). Outside that range TFLite saturates while the kernel does not:
tf-opt lowers QUANTIZE to a multiply, an add of the zero point and a narrowing cast, which wraps.

A result that comes out of a DEQUANTIZE (a model quantized inside) is checked within STEPS of its
quantization steps as well (TD_TOL_ABS), because the kernel's integer arithmetic is not TFLite's own:
TOSA's lowering of a quantized softmax, for one, approximates the exponential differently, and lands a
step or two away.

Parameter names default to the interpreter's tensor names, made C identifiers (without TFLite's
"serving_default_" prefix and ":N" suffix); result names default to "output" (output0, output1, ...
for several). --arg-order is forward_kernel's parameter order (scripts/kernel_arg_order.sh), as for
tf_testdata.py. Only float models: a quantized model's integer types are not in the format yet.
Needs a Python with TensorFlow.
"""
import argparse
import os
import re
import sys

import numpy as np
import tensorflow as tf

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tf_testdata import C_TYPES, write_testdata


def c_name(tensor_name):
    name = re.sub(r":\d+$", "", tensor_name)
    name = re.sub(r"^serving_default_", "", name)
    name = re.sub(r"\W", "_", name)
    return name if re.match(r"[A-Za-z_]", name) else "t_" + name


def input_range(interp, index):
    """The values a model input can take: what its QUANTIZE represents, else [-1, 1)."""
    tensors = {t["index"]: t for t in interp.get_tensor_details()}
    for op in interp._get_ops_details():
        if op["op_name"] == "QUANTIZE" and op["inputs"][0] == index:
            q = tensors[op["outputs"][0]]
            scale, zp = q["quantization"]
            info = np.iinfo(q["dtype"])
            return (info.min - zp) * scale, (info.max - zp) * scale
    return -1.0, 1.0


STEPS = 2


def output_step(interp, index):
    """The quantization step of a model output that a DEQUANTIZE produces, else 0."""
    tensors = {t["index"]: t for t in interp.get_tensor_details()}
    for op in interp._get_ops_details():
        if op["op_name"] == "DEQUANTIZE" and op["outputs"][0] == index:
            return float(tensors[op["inputs"][0]]["quantization"][0])
    return 0.0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("model")
    ap.add_argument("out")
    ap.add_argument("--kernel", required=True)
    ap.add_argument("--arg-order", default=None)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--low", type=float, default=None, help="default: the input's representable range")
    ap.add_argument("--high", type=float, default=None, help="default: the input's representable range")
    ap.add_argument("--param-names", default=None, help="one name per model input, space-separated")
    ap.add_argument("--result-names", default=None, help="one name per model output, space-separated")
    args = ap.parse_args()

    interp = tf.lite.Interpreter(model_path=args.model)
    interp.allocate_tensors()
    ins, outs = interp.get_input_details(), interp.get_output_details()
    dtypes = {np.dtype(d["dtype"]).name for d in ins + outs}
    if len(dtypes) != 1 or next(iter(dtypes)) not in C_TYPES:
        raise SystemExit(f"tflite_testdata.py: {args.model}'s inputs and outputs are {sorted(dtypes)}; only one "
                         f"of {sorted(C_TYPES)} is supported (a quantized model is not)")
    dtype = next(iter(dtypes))

    rng = np.random.default_rng(args.seed)
    inputs = []
    for d in ins:
        low, high = input_range(interp, d["index"])
        low = low if args.low is None else args.low
        high = high if args.high is None else args.high
        inputs.append(rng.uniform(low, high, size=tuple(d["shape"])).astype(dtype))
    for d, x in zip(ins, inputs):
        interp.set_tensor(d["index"], x)
    interp.invoke()
    goldens = [np.asarray(interp.get_tensor(d["index"]), dtype=dtype) for d in outs]

    params = args.param_names.split() if args.param_names else [c_name(d["name"]) for d in ins]
    results = (args.result_names.split() if args.result_names else
               ["output"] if len(outs) == 1 else [f"output{j}" for j in range(len(outs))])
    if len(params) != len(ins) or len(results) != len(outs):
        raise SystemExit(f"tflite_testdata.py: {len(ins)} input(s) and {len(outs)} output(s) need as many names")

    n = len(ins) + len(outs)
    order = [int(t) for t in args.arg_order.replace(",", " ").split()] if args.arg_order else list(range(n))
    if sorted(order) != list(range(n)):
        raise SystemExit(f"tflite_testdata.py: --arg-order must be a permutation of 0..{n - 1}, got {order}")

    dataset = f"uniform_seed{args.seed}"  # one word, as testdata.py reads it
    tol_abs = STEPS * max(output_step(interp, d["index"]) for d in outs)
    write_testdata(args.out, args.kernel, dataset, dtype, inputs, goldens, order, params, results,
                   "TFLite", "tflite", "scripts/tflite_testdata.py", tol_abs)


if __name__ == "__main__":
    main()
