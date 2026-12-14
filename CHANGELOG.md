# Molab - what's new

## 2.7.0
- Faster print(): loops that print a lot run about twice as fast. Text still appears right away, and always before errors, plots and input() prompts. (Turn it off with the environment variable MOLAB_FAST_PRINT=0)

## 2.6.0
- Indentation guides, like PyCharm and Colab: thin lines show each indent level in code, and the block your cursor is in lights up in violet

## 2.5.0
- A Run button on every .py file, like VS Code: it saves the file and runs all of it in a console underneath. The console keeps your variables, and Shift+Enter there runs just the current line

## 2.4.0
- Fixed: Molab dropped its connections to the browser 30 seconds after opening them. Notebooks reconnected by themselves, but the code tools gave up - that's why Jump to definition stayed grey
- Jump to definition, like VS Code / PyCharm: click a name and press Ctrl+B (or Alt+click) to open a package's source code in a new tab, read-only. Works on Windows without any links or settings
- Hover over a name to see its docs; real mistakes (misspelled names, missing imports) get a wavy underline
- The Molab page shows whether these code tools work, and the black window says so if they don't
- If the installer ever gets the CPU-only PyTorch on a PC with an NVIDIA GPU, it now fetches the GPU build by itself
- New colour themes in Settings > Theme: Molab Space (stars, nebula glow and neon colours), Molab Dark and Molab Light
- Terminal on Windows: no more red "Missing type name after '['" errors when it opens, it no longer disconnects after 30 seconds, and python3 works like python
- The Molab menu item is now called "Molab settings (.py copies)", so it isn't confused with JupyterLab's Settings menu

## 2.2.1
- GPU meter in the top bar: GPU use, GPU memory (VRAM) and temperature, live (hover for details)
- Updates are faster and more reliable: PyTorch's server is only contacted when PyTorch itself needs fixing, and if PyTorch can't be downloaded the other packages are still updated

## 2.2.0
- Variables panel also lists your functions and classes, and one odd object can no longer freeze the list
- Every notebook is also saved as a .py file next to it (turn off in Molab menu > Settings)

## 2.1.0
- New name: Molab (was Mo Colab). The installer copies your notebooks over from C:\MoColab
- Update button inside Molab: Molab menu > Check for updates > Update now
- A pop-up tells you when a new version is out

## 2.0.1
- Molab updates itself when you start it (small download; PyTorch is never re-downloaded)
- Variables panel opens beside your notebook (not on top of it) and its columns are easier to read

## 2.0.0
- Quotes and brackets close themselves, suggestions while you type, line numbers
- Run button on every cell and the run time under each cell
- Format notebook button, Variables panel, CPU / RAM meter
- One-click updates: double-click "Update Molab.bat" (only what changed is downloaded)

## 1.0.0
- First version: your own Colab on your own GPU, safe to close the browser tab
