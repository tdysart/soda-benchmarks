# A TFLite model checked against TFLite: include it in a model's Makefile after tosa_to_llvm.mk and
# before model_devpanda_tb.mk. bambu's testbench then runs the kernel on seeded inputs
# (scripts/tflite_testdata.py), and its result is checked against what TFLite's interpreter computes
# from the same .tflite file on the same inputs. Needs TensorFlow's Python first on PATH.
#
#   make model    the model directory, $(ODIR)/bambu-devpanda-tb/baseline with model.json, for a model
#                 consumer (soda-sst-system's docs/ModelFormat.md), with the bambu settings
#                 soda-sst-system runs: nangate45, NO_BRAM, 5 ns (model_devpanda_tb.mk's defaults)
#
# Uses MODEL_PATH (the .tflite file); the kernel is named after the model's directory.

TFLITE_KERNEL ?= $(notdir $(CURDIR))

$(ODIR)/testdata.h: $(MODEL_PATH) $(ODIR)/02_linalg.mlir $(SCRIPTS_DIR)/tflite_testdata.py $(SCRIPTS_DIR)/tf_testdata.py
	python $(SCRIPTS_DIR)/tflite_testdata.py $(MODEL_PATH) $@ --kernel $(TFLITE_KERNEL) \
	  --arg-order "$$($(SCRIPTS_DIR)/kernel_arg_order.sh $(ODIR)/02_linalg.mlir)"

SIMULATION_FILE_PATH = $(ODIR)/bambu_testbench.c

model: $(ODIR)/bambu-devpanda-tb/baseline/model.json
.PHONY: model
