LOCALVQE-1: Source from https://github.com/eschmidbauer/localvqe-c at 25e547eb614c93a82a0aa20ead05fcd6341ec78a, Apache-2.0. Source files are unchanged. The release build defines LV_SINGLE_THREAD to avoid pthread runtime dependencies and uses the portable CPU implementation without architecture-specific instructions.

LOCALVQE-2: Build with scripts/build_dereverb_localvqe.py on each native host. The de-reverb workflow processes audio using the resulting binary, the pinned model, and the packaged NumPy wheels.
