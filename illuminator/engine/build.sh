#!/bin/sh
cd "$(dirname "$0")" && gcc -O3 -ffast-math -fno-finite-math-only -fPIC -shared -o libkernel.so kernel.c -lm -Wl,-s
