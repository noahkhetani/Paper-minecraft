# Paper Minecraft

I saw Griffpatch's 2D Minecraft on Scratch and thought it was really cool, but it was
missing a lot of features from the real game. So I made this version to add them.

It's still a Scratch project underneath, so I kept it that way. The whole game is the
Scratch blocks in `extracted-sb3-file/project.json`. I added a small browser player so you
can run it without opening Scratch, and I wrote down how most of the game works in `docs/`
so it's easier to change. So far I've added things like enchantment levels, so Sharpness
goes from I to V and you level it up on the anvil.

## Playing it

```bash
cd player
npm install
npm start
```

Then open http://127.0.0.1:5050 and click to start. To host it, `render.yaml` sets it up as a
static site on [Render](https://render.com/). You can also open `paper-minecraft.sb3`
in [TurboWarp](https://turbowarp.org/). It uses a few TurboWarp extensions, so it won't run in
plain Scratch.

## Changing it

If you want to change something, start with [`docs/architecture.md`](docs/architecture.md).
It says which sprite does what, and the other docs cover individual systems like world
generation, mobs, combat and redstone. To read a sprite's blocks as plain code, use
`python tools/decompile.py <sprite name>`.

## Credits

- Original *Paper Minecraft* by [Griffpatch](https://scratch.mit.edu/users/griffpatch/).
- This modified version is by Noah Khetani.
- *Minecraft* is a trademark of Mojang Studios. This is an unofficial fan project.
