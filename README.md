# video-generator-turbo

Command-line tool that turns a short prompt, in any language, into an animated video in English (1920x1080, 24 fps unless the style sets another rate). Claude Code runs headless inside a container: a director writes the treatment, a producer builds and renders the film with the [lemo-opuscar](https://github.com/lemomo-ai/lemo-opuscar) library, and a reviewer checks the frames.

## Setup

1. Install Docker and make sure your user can run it (`docker info`).
2. Create the configuration file: `cp .env.example .env`
3. Create a token for your Claude subscription: run `claude setup-token`, then copy the token it prints into `.env` as `CLAUDE_CODE_OAUTH_TOKEN=...`. It lasts one year.

The environment variable `CLAUDE_CODE_OAUTH_TOKEN` takes precedence over `.env`.

## Usage

| Script | What it does |
|---|---|
| `scripts/docker-build.sh` | Only builds the image (the first build downloads several GB and takes a long time) |
| `scripts/docker-run.sh` | Only runs the image already built; fails if there is none |
| `scripts/docker-build-and-run.sh` | Both: use it after changing the code, the agents or the `Dockerfile` |

```bash
scripts/docker-build-and-run.sh "a golden retriever in a meadow, a butterfly lands on its nose, it sneezes"
scripts/docker-run.sh "un gatto insegue un palloncino" --duration 20 --style watercolor --no-music
```

The arguments of the two run scripts go to the CLI, and `output/` is mounted. Nothing is asked while it runs: it ends with the video, or with an error and a non-zero exit code.

| Option | Default | Description |
|---|---|---|
| `--duration` | `12` | Length in seconds, from 1 to 60 |
| `--style` | chosen by the director | A style from the table below |
| `--no-voice` | | No narration |
| `--no-subtitles` | | No subtitles |
| `--no-music` | | No music (sound effects stay) |
| `--output` | new file in `output/` | mp4 file to create; an existing file is never overwritten. It must be inside `output/` (relative paths start at the repository root) |

Each run keeps its project (treatment, source, credits, contact sheets, `claude.log`) in its own folder under `output/runs/`.

A run stops after **2 hours** or at an estimated **30 USD** at API list price (`TIMEOUT_SECONDS` and `MAX_BUDGET_USD` in `infrastructure/claude_producer.py`). The estimate is not what a subscriber is billed, and the call in progress can go slightly over. A failed run cannot be resumed.

## Styles

The 96 styles of the pinned library version. Styles that need an external image generator are left out. "3D" and "WebGL" come from the style's demo code: without a GPU they render in software, much more slowly. Some styles are meant for real material (footage, scans, data) and may need the network at run time.

| Category | `--style` | Name | Rendering |
|---|---|---|---|
| Edit & Documentary | `caption-news` | Caption News |  |
| Edit & Documentary | `newsreel` | 1920s Newsreel |  |
| Edit & Documentary | `countdown` | Live Countdown Split-screen |  |
| Edit & Documentary | `city-symphony` | City Symphony |  |
| Edit & Documentary | `visual-investigation` | Visual Investigation |  |
| Edit & Documentary | `kino-montage` | Constructivist Montage |  |
| Edit & Documentary | `telestrator` | Sports Telestrator |  |
| Edit & Documentary | `news-package` | Broadcast News Package |  |
| Painting & Illustration | `crayon-book` | Crayon Picture Book | WebGL, slower |
| Painting & Illustration | `watercolor` | Watercolor Brush |  |
| Painting & Illustration | `impasto` | Impasto Oil Painting | WebGL, slower |
| Painting & Illustration | `urban-sketch` | Urban Sketch · Pen & Wash | WebGL, slower |
| Painting & Illustration | `colored-pencil` | Colored-Pencil Science Illustration | 3D, slow |
| Sketch & Board | `one-line` | One-line Drawing |  |
| Sketch & Board | `whiteboard` | Whiteboard Explainer |  |
| Sketch & Board | `chalkboard` | Chalkboard | WebGL, slower |
| Sketch & Board | `sketchnote` | Sketchnote |  |
| Sketch & Board | `stick-explainer` | Stick-figure Explainer |  |
| Sketch & Board | `ipad-sketch` | Tablet Sketch Explainer |  |
| Sketch & Board | `marker-paper` | Marker on Paper |  |
| Traditional Crafts | `ink-wash` | Chinese Ink Wash | WebGL, slower |
| Traditional Crafts | `shadow-puppet` | Shadow Puppetry | WebGL, slower |
| Traditional Crafts | `ukiyoe` | Ukiyo-e |  |
| Traditional Crafts | `papercut-red` | Red Paper-cut |  |
| Traditional Crafts | `paper-lantern` | Paper-cut Lightbox | 3D, slow |
| Traditional Crafts | `stained-glass` | Stained Glass | WebGL, slower |
| Traditional Crafts | `gilded-illumination` | Gilded Illumination |  |
| Print & Printmaking | `risograph` | Risograph Print | WebGL, slower |
| Print & Printmaking | `halftone-dossier` | Halftone Dossier |  |
| Print & Printmaking | `woodcut` | Woodcut Print | WebGL, slower |
| Print & Printmaking | `engraving` | Copperplate Engraving |  |
| Print & Printmaking | `silkscreen-poster` | Silkscreen Travel Poster |  |
| Print & Printmaking | `printed-long-take` | Scratchboard Long Take | 3D, slow |
| Print & Printmaking | `pop-art` | Pop Art | WebGL, slower |
| Print & Printmaking | `vintage-collage` | Vintage Engraving Collage |  |
| Graphic & Type | `swiss-motion` | Swiss Motion Graphics |  |
| Graphic & Type | `spy-titles` | 60s Spy Title Sequence |  |
| Graphic & Type | `art-deco` | Art Deco |  |
| Graphic & Type | `pictogram-motion` | Pictogram Motion |  |
| Graphic & Type | `bauhaus-shapes` | Bauhaus Shapes |  |
| Graphic & Type | `flat-space-explainer` | Scale Zoom Explainer |  |
| Graphic & Type | `silhouette-rhythm` | Silhouette Rhythm | WebGL, slower |
| Line Diagrams | `blueprint` | Blueprint | WebGL, slower |
| Line Diagrams | `iso-infographic` | Isometric Infographic |  |
| Line Diagrams | `teardown` | Exploded Teardown | 3D, slow |
| Line Diagrams | `hardcore-info` | Line-Art Cutaway | 3D, slow |
| Line Diagrams | `precise-mechanism` | Color-Coded Mechanism | 3D, slow |
| Line Diagrams | `instruction-manual` | Instruction Manual Art |  |
| Line Diagrams | `pen-plotter` | Pen Plotter | 3D, slow |
| Line Diagrams | `assembly-line-diagram` | Assembly-Line Diagram |  |
| Cartoons | `rubber-hose` | 1930s Rubber Hose Cartoon |  |
| Cartoons | `cel-anime-80s` | 80s Cel Anime | WebGL, slower |
| Cartoons | `scifi-toon` | Sci-Fi Sitcom Toon |  |
| Cartoons | `midcentury-toon` | Mid-century Cartoon |  |
| Games | `pixel-rpg` | 16-bit Pixel RPG |  |
| Games | `hd-2d` | 2.5D Pixel Art | 3D, slow |
| Games | `microgame` | Microgame Frenzy | WebGL, slower |
| Games | `game-show` | Rhythm Game Show |  |
| Film & Tape | `ascii-crt` | CRT ASCII Terminal | WebGL, slower |
| Film & Tape | `silent-film` | 1920s Silent Film | WebGL, slower |
| Film & Tape | `backrooms` | Liminal Found Footage | 3D, slow |
| Film & Tape | `scratch-film` | Scratch Film |  |
| Film & Tape | `double-exposure` | Double Exposure | WebGL, slower |
| Screens & Interfaces | `dark-keynote` | Dark Tech Keynote |  |
| Screens & Interfaces | `living-screencast` | Mascot Screencast |  |
| Screens & Interfaces | `hologram-hud` | Sci-fi Hologram HUD |  |
| Screens & Interfaces | `desktop-flythrough` | Tabletop App Flythrough | 3D, slow |
| Screens & Interfaces | `spreadsheet` | Spreadsheet Film |  |
| Screens & Interfaces | `one-bit-dither` | 1-bit Dither | 3D, slow |
| Light & Lines | `circuit-board` | Circuit Board |  |
| Light & Lines | `firefly-pointillism` | Firefly Pointillism |  |
| Light & Lines | `flow-field` | Flow-field Wind Lines | WebGL, slower |
| Light & Lines | `oscilloscope-math` | Oscilloscope Math |  |
| Light & Lines | `neon-tubes` | Neon Tubes | WebGL, slower |
| 3D & Miniature | `brick-toy` | Brick Toy | 3D, slow |
| 3D & Miniature | `paper-popup` | Paper Pop-up Book | 3D, slow |
| 3D & Miniature | `tilt-shift` | Tilt-Shift Miniature | 3D, slow |
| 3D & Miniature | `lowpoly-island` | Low-poly Isometric Island | 3D, slow |
| 3D & Miniature | `glass-product` | Glass Product Render | 3D, slow |
| 3D & Miniature | `memphis-diorama` | Memphis Diorama | 3D, slow |
| 3D & Miniature | `isometric-picture-book` | Isometric People Scene |  |
| 3D & Miniature | `crayon-world` | Crayon World 3D | 3D, slow |
| Instruments & Evidence | `satellite-briefing` | Satellite Briefing | WebGL, slower |
| Instruments & Evidence | `briefing-board` | Engineering Briefing Board |  |
| Instruments & Evidence | `lidar-survey` | LiDAR Survey | 3D, slow |
| Instruments & Evidence | `microscope` | Under the Microscope |  |
| Instruments & Evidence | `archive-lighttable` | Archive Light Table | WebGL, slower |
| Instruments & Evidence | `security-xray` | Security X-ray | 3D, slow |
| Instruments & Evidence | `dark-documentary` | Radar Sweep Documentary | 3D, slow |
| Instruments & Evidence | `thermal-camera` | Thermal Camera | 3D, slow |
| Data & Maps | `dataviz` | Data Storytelling |  |
| Data & Maps | `white-model` | Projection-Mapped Model | 3D, slow |
| Data & Maps | `data-physical` | Data Physicalization | 3D, slow |
| Data & Maps | `transit-map` | Transit Map | WebGL, slower |
| Data & Maps | `map-explainer` | 3D Map Explainer | 3D, slow |
| Data & Maps | `pip-simulation` | Blob Simulation | 3D, slow |

## Architecture

```
src/video_generator_turbo/
  domain/          request and errors, no third-party imports
  application/     the GenerateVideo use case and the ports it needs
  infrastructure/  adapters: Claude Code, orchestration prompt, style library, ffprobe, S3, settings
  cli.py           argument parsing and wiring
.claude/agents/    the director, producer and reviewer subagents
scripts/           docker-build.sh, docker-run.sh, docker-build-and-run.sh
Dockerfile         the image: ffmpeg 7, Node, Claude Code and the library with all its assets
```

The main Claude session follows `infrastructure/orchestrator_prompt.md` and relays the work between the agents through files. When Claude exits, `ffprobe` checks that the film exists, that its duration is right (within 1 s or 10%) and that it has audio if voice or music were asked for.

To update the library or Claude Code, change `LEMO_OPUSCAR_COMMIT` or `CLAUDE_CODE_VERSION` in the `Dockerfile`, and the table above.

Tests: `uv run python -m unittest discover tests`

## Security limits

- The agents have an **unrestricted shell** and network access. The container is the only boundary, so the CLI refuses to run outside it. Do not mount anything else into it.
- **The agents can read the Claude token.** A prompt, or a web page they open, could make them leak it. Run only prompts you trust, and revoke the token if in doubt.
- Claude gets a short list of environment variables: no AWS variables. The CLI also hides its own environment from its child processes. This does not replace a minimal job role.
- The container runs as a non-root user and the library is read-only for it.

## Licences

The videos you make are yours. The lemo-opuscar documentation (guides and style prompts) is CC BY-NC 4.0, and its code and assets have their own licences: see the library's `LICENSE` and the `CREDITS` file of each run.

## Running on AWS Batch

The infrastructure is not part of this repository. It has to honour this contract (Batch on Fargate, image built from this `Dockerfile`):

- **Command:** the CLI arguments, e.g. `["a cat chases a balloon", "--duration", "20"]`.
- **AWS detection:** `AWS_BATCH_JOB_ID`, set by Batch. The video is then uploaded to S3.
- **Environment:** `VIDEO_S3_BUCKET` (required: without it the job fails before spending anything), `VIDEO_S3_PREFIX` (optional).
- **Secret:** `CLAUDE_CODE_OAUTH_TOKEN`, injected from Secrets Manager through the job definition's `secrets`.
- **Job role:** only `s3:PutObject` on `arn:aws:s3:::<bucket>/<prefix>/*`.
- **Execution role:** pull the image, write logs, `secretsmanager:GetSecretValue` on that one secret.
- **Resources (suggested):** 8 vCPU, 16 GB memory, 40 GB ephemeral disk. Fargate has no GPU.
- **Retries and timeout:** a single attempt (a retry pays for the whole film again) and a job timeout above the CLI's 2 hours, e.g. 9000 seconds.
- Do not enable `initProcessEnabled`, and do not run the container as root.

The object is stored as `<prefix>/<name>.mp4`, by default `<name from the prompt>-<date>-<time>.mp4`. **Only the mp4 is uploaded**: the `.srt`, `CREDITS`, the treatment and the rest of the run folder are lost with the job.

**The job logs may contain the token**: they include Claude's messages and the commands the agents run. Restrict access to the log group and revoke the token if it appears.
