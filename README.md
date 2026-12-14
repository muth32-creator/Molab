# Molab

Molab is your own Colab. Notebooks run on **your own GPU and CPU**, on your PC. It has no time limits and no idle disconnects, and closing the browser tab doesn't stop your work or lose its output.

## What you need

- Windows 10 or 11 (Linux also works, see the end of this file)
- An NVIDIA GPU with a recent driver (without one, Molab runs on the CPU)
- About 8 GB of free disk space, and internet for the first install

## Install (once, about 10-20 minutes)

1. **Before unzipping:** right-click the zip, choose **Properties**, tick **Unblock**, then click **OK**. This stops Windows from warning about the scripts.
2. Unzip it and move the **Molab** folder to a short path that isn't in OneDrive, e.g. `C:\Molab`.
3. Double-click **Install Molab.bat**. It downloads Python 3.12, the PyTorch build that matches your GPU driver, and JupyterLab, then tests your GPU. At the end you should see a line like:

   `GPU ready: NVIDIA GeForce RTX 5060 Laptop GPU (8.0 GB, compute capability 12.0)`

If Windows says *"Windows protected your PC"*, click **More info**, then **Run anyway**.

## Use it

- Double-click the **Molab** icon on your Desktop (or **Start Molab.bat**).
- A black **Molab** window opens. That's the engine, so leave it open. Then Molab opens in your browser.
- Start with **Welcome to Molab**. It checks your GPU, compares GPU and CPU speed, and trains a small model that resumes from checkpoints.
- Your notebooks live in `Molab\notebooks` and save automatically.
- **To stop Molab**, close the black window.
- If you click the icon while Molab is already running, it just opens it in your browser again.

## Why it doesn't disconnect

- It runs on your PC, so there's no 12-hour limit, no idle timeout and no "are you still there?" box.
- Cells run in the Molab engine, not in the browser tab. You can close the tab, close the browser or reload the page, and the cell keeps running while its output keeps being saved into the notebook. Open the notebook again to see everything.
- While the black window is open, Molab stops Windows from going to sleep on its own. Closing a laptop lid can still put it to sleep. To change that, go to *Control Panel > Power Options > Choose what closing the lid does* and set it to *Do nothing* (plugged in).
- Your work **does** stop if you close the black window or if the PC shuts down, restarts or sleeps. For long training runs, save checkpoints. The Welcome notebook shows how.

## Handy features

- **Quotes and brackets close themselves.** Type `"` and you get `""`, type `(` and you get `()`.
- **Suggestions while you type,** like Colab. Press **Shift + Tab** to see a function's help.
- **▶ run button on every cell,** and the **run time** shown under each cell.
- **Format notebook** button to tidy your code, and a **Variables** button that lists every variable, function and class (like Colab's {x} panel).
- **Jump to definition, like VS Code / PyCharm:** click a name and press **Ctrl + B** (or **Alt + click**) to open the package's source code in a new tab, read-only. Rest the mouse on a name for its docs; real mistakes get a wavy underline.
- **.py copies:** each notebook is also saved as a `.py` file next to it, with `# %%` cells that VS Code can run. A `.py` file you wrote yourself is never overwritten. Turn it off in **Molab menu > Molab settings**.
- **CPU / RAM / GPU meter** in the top-right corner: GPU use, GPU memory (VRAM) and temperature, updated every 2 seconds. Hover over it for the exact numbers.
- **Line numbers** in code cells, and **indentation guides**: thin lines show each indent level, and the block you're in lights up.
- **Colour themes:** *Settings > Theme* has **Molab Space** (a starry dark theme with neon colours), **Molab Dark** and **Molab Light**, next to JupyterLab's own.
- **Run button for .py files:** open any `.py` file and click **Run** at the top. The whole file runs in a console underneath, like VS Code's Run Python File.
- **Terminal** (*File > New > Terminal*): use plain `pip install ...` there (no `%`). `python3` works too.

## Coming from Colab

- `%pip install something` installs into Molab's own Python, and nothing else on your PC is touched. Restart the kernel afterwards. In Molab's Terminal, use plain `pip install something` (no `%`).
- **Files:** read them straight from disk, e.g. `pd.read_csv("D:/datasets/train.csv")`, or drag files into the file browser on the left. You don't need to upload anything or mount Google Drive.
- **Your Colab notebooks:** in Colab, choose *File > Download > Download .ipynb*, then put the file in `Molab\notebooks`. Delete any `from google.colab import ...` / `drive.mount(...)` lines.
- **Progress bars:** `tqdm`, `tqdm.auto` and `tqdm.notebook` all show as text bars that keep updating even with the tab closed. Interactive widgets (ipywidgets sliders, buttons) don't work in Molab.
- **Windows + PyTorch DataLoader:** in notebooks, use `num_workers=0`, or put your `Dataset` class in a `.py` file next to the notebook and import it.

## Use the same Python in VS Code

In VS Code, choose the interpreter `C:\Molab\.venv\Scripts\python.exe` (*Python: Select Interpreter*, or *Select Kernel > Python Environments* in a notebook). That gives you the same GPU-ready PyTorch as Molab.

## Updating (no need to download again)

- **Inside Molab:** open the **Molab** menu at the top and choose **Check for updates**. If there's a newer version, click **Update now**. Molab restarts by itself in about a minute and reloads the page.
- A pop-up in Molab also tells you when a new version is out, and Molab updates itself when you start it.
- Updates come from [github.com/muth32-creator/Molab](https://github.com/muth32-creator/Molab). Only Molab's own files (a few hundred KB) and any changed package are downloaded. **PyTorch, the big 2.5 GB part, is not downloaded again.**
- Your notebooks, settings and private key are kept, and a backup of the previous version goes into `.molab\backups`.
- Without Molab open, you can double-click **Update Molab.bat** instead. Run it after updating your NVIDIA driver too: it notices if PyTorch can't use your GPU and fixes it.
- To get the newest PyTorch on purpose, run `"Update Molab.bat" --pytorch` in a terminal (big download).

## Fix, remove

- **If the install stopped halfway** (for example, the internet dropped), run **Install Molab.bat** again. It continues where it stopped.
- **Something not working?** Open a terminal in the Molab folder (type `cmd` in the folder's address bar and press Enter) and run `"Start Molab.bat" --verbose` to see every message.
- **Other options:** `--port 9000` uses a different port, and `--allow-sleep` lets the PC sleep while Molab is open.
- **Uninstall:** delete the Molab folder and the *Molab* Desktop and Start-menu icons. To free about 3 GB of cached downloads, run `uv cache clean`.

## Privacy

Molab only listens on `127.0.0.1`, which is your own PC. It also needs the private key in `.molab\token.txt`, so other devices on your Wi-Fi can't open it.

## What's inside

| | |
|---|---|
| `Install Molab.bat` / `Start Molab.bat` / `Update Molab.bat` | the three buttons |
| `CHANGELOG.md` | what changed in each version |
| `notebooks\` | your work |
| `molab\molab.py` | installer and launcher |
| `molab\config\` | Molab's settings: no timeouts, run-on-server, editor features, the Molab look |
| `.venv\` | Molab's own Python (created by the installer) |
| `.molab\` | private key, history and settings (created by the installer) |

Built on JupyterLab 4.6, jupyter-collaboration and jupyter-server-nbmodel (which runs cells on the server), plus PyTorch from pytorch.org. The `uv` tool picks the PyTorch build that matches your driver.

## Linux

```bash
./install.sh     # once
./start.sh       # every time
./update.sh      # get the newest version
```
