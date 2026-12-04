# TFLITE models

Each subfolder contains a different model and Makefile to process the model with
mlir tools.

## Checked against TFLite

`anomaly_detection`, `keyword_spotting` and `visual_wake_words` take and return float32, so `make model` in
their directories (with TensorFlow's Python first on `PATH`) makes a model directory,
`output/bambu-devpanda-tb/baseline` with `model.json`, for a model consumer such as soda-sst-system
([scripts/mkinc/tflite_model.mk](../../scripts/mkinc/tflite_model.mk)). bambu's testbench runs the kernel on
seeded inputs, and `scripts/tflite_testdata.py` checks the result against what TFLite's interpreter computes
from the same `.tflite` file.

Two things are particular to these models, because they are quantized inside (their float input is quantized
to int8, every layer computes in integers, and the result is dequantized):

* **The inputs are drawn from the range the model's input quantization represents.** Outside it TFLite
  saturates and the kernel does not: tf-opt lowers `QUANTIZE` to a multiply, an add of the zero point and a
  narrowing cast, which wraps. An input below that range changes the result completely.
* **A result may be two of its quantization steps off** (`TD_TOL_ABS`, `tolerance_abs` in `model.json`). The
  kernel's integer arithmetic comes from TOSA's lowering, not from TFLite's kernels, and a quantized softmax,
  for one, approximates the exponential differently.

`image_classification` takes and returns int8, which the test data's format does not carry yet, so it has no
`make model`.
