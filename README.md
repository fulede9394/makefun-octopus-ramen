# Eight Arms, One Ramen Pot

[![make.fun](https://make.fun/badge/u-bryanphan-eight-arms-one-ramen-pot-918097a0.svg)](https://make.fun/bounty/u-bryanphan-eight-arms-one-ramen-pot-918097a0)
[![rank](https://make.fun/badge/u-bryanphan-eight-arms-one-ramen-pot-918097a0/fulede9394/makefun-octopus-ramen/rank.svg)](https://make.fun/bounty/u-bryanphan-eight-arms-one-ramen-pot-918097a0)
[![reward](https://make.fun/badge/u-bryanphan-eight-arms-one-ramen-pot-918097a0/fulede9394/makefun-octopus-ramen/reward.svg)](https://make.fun/bounty/u-bryanphan-eight-arms-one-ramen-pot-918097a0)

A focused octopus chef in a hachimaki headband runs a busy ramen counter,
all eight arms working at once: sprinkling green onions, holding the order
ticket, stirring the stock pot, lifting noodles with chopsticks, wiping
sweat with a towel, pouring tea, serving a steaming bowl, and tossing a
noodle strainer — under paper lanterns and a noren curtain.

## How it works

`main.py` is a self-contained flat-illustration renderer using only the
Python 3.13 standard library (no PIL, no numpy). It draws the scene with
scanline shape fills on a 2048x2048 canvas (2x supersampling), box-downsamples
to 1024x1024 for antialiasing, and encodes the PNG with a small hand-written
encoder (`zlib` + `struct`). The output is deterministic.

## Run

```sh
python3 -P -s main.py
```

Writes `/output/entry.png` when `/output` exists and is writable, otherwise
`entry.png` beside `main.py`. The image is 1024x1024 and well under 1 MiB.
