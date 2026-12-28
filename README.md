# Paper Minecraft

I saw Griffpatch's 2D Minecraft on Scratch and thought it was really cool, but it was
missing a lot of features from the real game. So I made this version to add them.
If you dont want to set it up you can just play here:https://paper-minecraft-jl6r.onrender.com/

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
