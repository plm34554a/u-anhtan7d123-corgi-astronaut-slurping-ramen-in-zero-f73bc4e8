# Corgi Astronaut Slurping Ramen in Zero Gravity

A make.fun bounty entry: a program that outputs one original picture of a
cheerful corgi dog in a tiny astronaut spacesuit, floating in zero gravity
beside a window overlooking Earth while trying to eat instant ramen noodles
with chopsticks.

## How it works

`main.py` is pure Python 3.13 standard library (no Pillow). It contains a
small scanline rasterizer (ellipses, rotated ellipses, polygons, capsules,
bezier strokes, arcs, alpha blending, circular clipping) and draws the whole
scene procedurally at 2x supersampling: the station porthole with Earth and
stars, the corgi in its glass helmet and white/orange spacesuit, the floating
ramen cup, noodle strands drifting in zero-G, escaping broth droplets, onion
rings, a runaway narutomaki and an escaping dog biscuit. The image is
downsampled to 1024x1024 and written as a PNG with `zlib`/`struct`.

## Run

```sh
python3 main.py
```

Writes `/output/entry.png` when `/output` exists (the grading sandbox),
otherwise `./entry.png`. Output is 1024x1024, well under 1 MiB.

## License

MIT — see `LICENSE`.
