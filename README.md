# IRIS

> **Intelligent Real-time Interactive System** — a local Python desktop assistant that helps you understand, remember, and operate your screen.

[![Python checks](https://github.com/vincenzo-afk/IRIS/actions/workflows/ci.yml/badge.svg)](https://github.com/vincenzo-afk/IRIS/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.x-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Repository](https://img.shields.io/badge/GitHub-vincenzo--afk%2FIRIS-181717?logo=github)](https://github.com/vincenzo-afk/IRIS)

[Watch the showcase video](video/renders/iris-overview.mp4) · [Report a bug](https://github.com/vincenzo-afk/IRIS/issues/new) · [Request a feature](https://github.com/vincenzo-afk/IRIS/issues/new) · [View the source](https://github.com/vincenzo-afk/IRIS)

## Table of Contents

- [About the Project](#about-the-project)
- [Tech Stack](#tech-stack)
- [Getting Started](#getting-started)
- [Usage](#usage)
- [API Reference](#api-reference)
- [Project Structure](#project-structure)
- [Features & Roadmap](#features--roadmap)
- [Testing](#testing)
- [Deployment](#deployment)
- [Contributing](#contributing)
- [Security](#security)
- [License](#license)
- [Acknowledgments](#acknowledgments)
- [Footer](#footer)

---

## <a name="about-the-project"></a>About the Project

IRIS is a desktop assistant that sees your screen, answers questions about it, and can operate the mouse and keyboard for you. It works with almost any AI provider, hosted or local.

- **Any provider.** Gemini, OpenAI, Anthropic, OpenRouter, Groq, Mistral, xAI, Together, Ollama, LM Studio, or any OpenAI-compatible URL. The model must support images and tool calling.
- **Several tasks at once.** Questions, searches and page reads run side by side. Tasks that need the mouse and keyboard take turns, because there is only one of each.
- **Batched actions.** The model can click many points, type and press keys in a single turn instead of one model call per click.
- **Exact clicks on Windows.** IRIS reads the names and positions of buttons, links and fields from the app in front, so the model can click by name instead of estimating pixels. It falls back to the screenshot when an app exposes nothing.
- **You stay in charge.** On Windows, IRIS pauses when you touch the mouse or keyboard, then looks again before continuing. Press **Adjust** on a running task to change its direction.
- **Shows you where.** Ask "where do I change this?" and IRIS can draw a labelled box on the screen.
- **Routines.** Save a request and run it with one click, or daily at a set time while the app is open.
- **Live detail.** Every action, its result, the elapsed time and the step count are visible, and every task can be stopped.
- **Approvals.** IRIS asks before consequential actions, or before every action if you prefer.

### Project showcase

The video predates the desktop app and shows the earlier command-line version.

<video src="video/renders/iris-overview.mp4" controls muted playsinline width="100%">
  <a href="video/renders/iris-overview.mp4">Download the IRIS showcase video</a>
</video>

### How a task runs

```mermaid
flowchart LR
    ASK[Request] --> SHOT[Screenshot]
    SHOT --> MODEL[AI model]
    MODEL -->|answer| DONE[Streamed reply]
    MODEL -->|one or more actions| ACT[Run the whole batch]
    ACT --> WAIT[Wait until the screen settles]
    WAIT --> SHOT
```

The model looks at the screenshot directly, so each step needs one model call. IRIS continues as soon as the screen stops changing rather than sleeping for a fixed time.

---

## <a name="tech-stack"></a>Tech Stack

| Area | Technology |
|---|---|
| Desktop app | CustomTkinter |
| AI access | `httpx` streaming client for OpenAI-style `/chat/completions` |
| Screen | `mss`, Pillow |
| Mouse, keyboard, hotkeys | `pynput` |
| Speech | `faster-whisper`, `sounddevice`, `pyttsx3`; optional ElevenLabs and gTTS |
| Memory | SQLite full-text search; optional Mem0 Cloud |
| Web | `ddgs`, `httpx`, BeautifulSoup |
| Key storage | `keyring` (system keychain) |
| Tests | `pytest` against a local fake provider |

---

## <a name="getting-started"></a>Getting Started

### Prerequisites

You need Python 3 available as `python3`, a working desktop session, and permissions for the capabilities you intend to use. Voice modes need an accessible microphone and audio output. Screen and computer-control modes need a desktop environment where `mss` and `pynput` can operate.

You also need an API key for one AI provider, or a local server such as Ollama or LM Studio with a model that supports images and tool calling.

### Installation

Windows:

```powershell
git clone https://github.com/vincenzo-afk/IRIS.git
cd IRIS
powershell -ExecutionPolicy Bypass -File setup.ps1
.\venv\Scripts\python.exe main.py
```

macOS or Linux:

```bash
git clone https://github.com/vincenzo-afk/IRIS.git
cd IRIS
bash setup.sh
source venv/bin/activate
python main.py
```

On first launch, open **Settings**, choose a provider, paste its API key, and press **Test connection**. Keys go to your system keychain. You can use environment variables or `.env` instead; see [`.env.example`](.env.example).

### Configuration

All other options are in the Settings page and saved to `data/settings.json`. The ones that matter most for speed:

| Setting | Effect |
|---|---|
| Model | The largest factor. Pick a small, fast model with image support. |
| Thinking | Lower is faster. |
| Screenshot width | Smaller uploads and processes faster, but small text is harder to read. |
| Click coordinates | If clicks land in the wrong place with your model, switch between `normalized` and `pixels`. |

---

## <a name="usage"></a>Usage

```bash
python main.py                                    # desktop app
python main.py --mode do --task "Open Notepad"    # one task from the terminal
python main.py --mode chat                        # terminal chat, cannot control the computer
python main.py --mode voice                       # say "Hey IRIS, ..."
python main.py --mode teach                       # explains what the cursor rests on
python main.py --mode watch                       # describes the screen when it changes
```

| Shortcut | Action |
|---|---|
| Ctrl+Alt+Space | Quick bar, from any app |
| Ctrl+Alt+X | Stop everything |
| Esc twice, while IRIS is acting | Stop that task (Windows) |
| Mouse to the top-left corner | Stop the task using the mouse |

### Agent tools

| Group | Tools |
|---|---|
| Mouse | `click_elements`, `click` (single, double, triple), `click_many`, `drag`, `move_mouse`, `scroll` |
| Keyboard | `type_text`, `press_key`, `hotkey`, `get_clipboard` |
| Apps and web | `open_app`, `open_url`, `web_search`, `scrape_url` |
| To-do list | `add_task`, `list_tasks`, `mark_task_done` |
| Flow | `wait`, `confirm_action`, `highlight` |

### Rebuild the showcase video

The editable video source is [`video/index.html`](video/index.html). The project uses a local GSAP dependency and HyperFrames for validation and MP4 rendering.

```bash
cd video
npm install
npx hyperframes lint
npx hyperframes check --snapshots
npx hyperframes render --quality high --output renders/iris-overview.mp4
```

The generated MP4 is stored at [`video/renders/iris-overview.mp4`](video/renders/iris-overview.mp4). Snapshot PNGs are ignored as local verification artifacts.

---

## <a name="api-reference"></a>API Reference

IRIS is a local application and exposes no HTTP API. It sends screenshots and text to the AI provider you choose, search queries to the search engines used by `ddgs`, and optionally data to Mem0 or ElevenLabs.

---

## <a name="project-structure"></a>Project Structure

```text
IRIS/
├── .env.example                 # Environment-variable template
├── .github/workflows/ci.yml     # Python syntax-check workflow
├── .gitignore                   # Secrets and runtime-artifact exclusions
├── README.md                    # Project documentation and showcase embed
├── CONTRIBUTING.md              # Setup, validation, and pull-request guidance
├── SECURITY.md                  # Security and vulnerability-reporting guidance
├── config.py                    # Constants and saved user settings
├── main.py                      # Entry point and terminal modes
├── requirements.txt             # Python dependencies
├── setup.ps1 / setup.sh         # Setup for Windows / macOS and Linux
├── core/
│   ├── agent.py                 # Tools and the see-act loop
│   ├── tasks.py                 # Runs several tasks at once
│   ├── llm.py                   # Provider list and streaming client
│   ├── vision.py                # Capture, coordinates, settle detection
│   ├── automation.py            # Mouse, keyboard and clipboard
│   ├── elements.py              # Button names and positions (Windows)
│   ├── routines.py              # Saved and scheduled requests
│   ├── memory.py                # Local memory store
│   └── voice.py                 # Speech in and out
├── ui/
│   ├── app.py                   # Main window, quick bar, status strip
│   ├── routines_page.py         # Routines
│   └── settings_page.py         # Settings
├── tests/                       # Automated tests
├── overlay/
│   ├── cursor_widget.py         # Cursor-following Tkinter widget
│   └── teach_mode.py            # Hover-to-explain behavior
├── tools/
│   ├── input_tools.py           # Input helper exports
│   ├── screen_tools.py          # Screen helper wrappers
│   ├── system_tools.py          # App, clipboard, notification, and window helpers
│   ├── task_tools.py            # JSON-backed task persistence
│   └── web_tools.py             # Search and page-text extraction
└── video/
    ├── index.html               # Editable HyperFrames composition
    ├── package.json              # JavaScript video-tool manifest
    ├── package-lock.json         # Locked video-tool dependency tree
    └── renders/iris-overview.mp4 # Rendered README showcase
```

Runtime directories such as `venv/`, `logs/`, `screenshots/`, and `data/` are created or populated locally and are intentionally not part of the source tree.

---

## <a name="features--roadmap"></a>Features & Roadmap

### Known limitations

- In the default approval mode, IRIS relies on the AI model to recognise a consequential action. Choose **Ask before: every action** for a guarantee.
- It works from screenshots, not a live video feed.
- Pausing for your input, Esc twice and clicking by name work on Windows only. Elsewhere, using the mouse during a task can disrupt it.
- Scheduled routines run only while the app is open, and are skipped if missed by more than five minutes.
- Hiding IRIS's own status strip from screenshots works on Windows 10 2004 and later only.
- Linux on Wayland restricts global hotkeys, input and capture.

---

## <a name="testing"></a>Testing

```bash
pip install pytest
python -m pytest
```

The tests use a local fake provider and never touch the real mouse, keyboard or network. GitHub Actions runs them on pushes and pull requests to `main`.

For the showcase video, the validated local checks are:

```bash
cd video
npx hyperframes lint
npx hyperframes check --snapshots
```

The final video render is a 27-second, silent MP4 produced from `video/index.html`. The validation run passed runtime and layout checks; HyperFrames reports a non-blocking timeline-density warning for the single composition and small corner-label contrast warnings in its diagnostics.

---

## <a name="deployment"></a>Deployment

IRIS currently targets local desktop execution. No Dockerfile, container image, installer, cloud deployment manifest, or release package is included. The supported workflow is to create a virtual environment, install the requirements, configure `.env`, and run `main.py` on the desktop that IRIS is intended to observe or control.

Before any unattended or shared-machine deployment, the project would need an explicit packaging strategy, platform-specific permission documentation, dependency locking, service and API-key isolation, a persistent-memory plan, and end-to-end safety tests.

---

## <a name="contributing"></a>Contributing

Contributions are welcome through focused pull requests. Read [`CONTRIBUTING.md`](CONTRIBUTING.md) for setup, validation, branch guidance, and pull-request expectations.

Please keep changes narrowly scoped, avoid committing secrets or runtime data, document behavior changes in the README, and describe any new network request, permission, external service, or computer-control behavior. A pull request should include the exact validation command or manual scenario used.

---

## <a name="security"></a>Security

IRIS is a privileged desktop automation program. Depending on the mode and configuration, it can capture screen contents, record microphone input, read the clipboard, send images or text to third-party AI services, fetch web pages, and control the mouse and keyboard.

Use environment variables for credentials, keep `.env` local, avoid unattended `DO` or `VOICE` operation on sensitive machines, and inspect the target screen before granting an action-heavy goal. Report vulnerabilities privately according to [`SECURITY.md`](SECURITY.md); do not publish exploit details, credentials, personal captures, audio, clipboard data, or task data in a public issue.

---

## <a name="license"></a>License

This repository does not currently contain a `LICENSE` file. Until the owner adds a license, the source should be treated as **all rights reserved** and should not be redistributed or reused beyond permissions granted by the copyright holder.

---

## <a name="acknowledgments"></a>Acknowledgments

IRIS is maintained by [vincenzo-afk](https://github.com/vincenzo-afk). The implementation uses httpx, CustomTkinter, Pillow, mss, pynput, faster-whisper, ddgs, BeautifulSoup, and related Python packages listed in [`requirements.txt`](requirements.txt).

The README showcase uses [HyperFrames](https://github.com/heygen-com/hyperframes) and [GSAP](https://gsap.com/) to keep the project video editable as HTML.

---

## <a name="footer"></a>Footer

[Back to top](#iris) · [GitHub repository](https://github.com/vincenzo-afk/IRIS) · [Issues](https://github.com/vincenzo-afk/IRIS/issues)

For security reports, use the private reporting guidance in [`SECURITY.md`](SECURITY.md). For general project questions, open a concise issue with reproducible steps and redact secrets and personal data.

**Built by [vincenzo-afk](https://github.com/vincenzo-afk).**

## References

1. [Google Gemini API documentation](https://ai.google.dev/gemini-api/docs)
2. [Mem0 documentation](https://docs.mem0.ai/)
3. [Python documentation](https://docs.python.org/3/)
4. [HyperFrames repository](https://github.com/heygen-com/hyperframes)
5. [GitHub Topics documentation](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository-with-topics)
