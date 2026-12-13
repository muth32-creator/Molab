/* Molab tools:
   - a "Run" button on every .py file: saves it and runs the whole file in a console underneath
     (like VS Code's Run Python File; the console keeps your variables, Shift+Enter runs lines)
   - package code opened with "Jump to definition" (Ctrl+B) is shown read-only.
   Those files belong to installed packages (prettytable, torch, ...); editing them would
   change the package for every notebook, so the editor is locked and the tab says
   "(read-only)". Molab's server refuses to save them as well.
   A tiny JupyterLab add-on written by hand (no build step). */
var _JUPYTERLAB;
(_JUPYTERLAB = _JUPYTERLAB || {})["molab-tools"] = (function () {
  "use strict";
  var PREFIX = ".lsp_symlink/";
  var shareScope = {};
  var Widget = null;

  function shared(name) {
    var versions = shareScope[name] || {};
    var keys = Object.keys(versions);
    if (!keys.length) return Promise.reject(new Error("Molab tools: " + name + " not found"));
    var pick = keys.filter(function (k) { return versions[k].loaded; })[0] || keys.sort().pop();
    return Promise.resolve(versions[pick].get()).then(function (factory) { return factory(); });
  }

  var PLAY = '<svg viewBox="0 0 16 16" width="12" height="12" aria-hidden="true"><path d="M4 2.5v11l9-5.5z" fill="currentColor"/></svg>';

  function runFile(app, widget, node) {
    if (node.disabled) return;
    node.disabled = true;
    node.classList.add("molab-running");
    var context = widget.context;
    var save = context.model && context.model.dirty ? context.save() : Promise.resolve();
    return save.then(function () {
      app.shell.activateById(widget.id);
      var panel = widget.__molabConsole;
      if (panel && !panel.isDisposed) return null;
      // the same console JupyterLab's "Create Console for Editor" makes, but with Molab's Python
      // chosen straight away instead of asking which kernel to use
      return app.commands.execute("console:create", {
        path: context.path,
        preferredLanguage: "python",
        ref: widget.id,
        insertMode: "split-bottom",
        activate: false,
        kernelPreference: { name: "python3", shouldStart: true, canStart: true }
      }).then(function (p) {
        widget.__molabConsole = p;
        app.shell.activateById(widget.id);
        // wait until Python is ready in the new console, or the first run would be lost
        return p && p.sessionContext ? p.sessionContext.ready : null;
      });
    }).then(function () {
      return app.commands.execute("fileeditor:run-all");
    }).catch(function (e) {
      console.warn("Molab: could not run the file", e);
    }).then(function () {
      node.disabled = false;
      node.classList.remove("molab-running");
    });
  }

  function addRunButton(app, widget) {
    var context = widget && widget.context;
    if (!Widget || !context || widget.__molabRun || !widget.toolbar) return;
    var path = typeof context.path === "string" ? context.path : "";
    if (!/\.py$/i.test(path) || path.indexOf(PREFIX) === 0) return;
    if (!(widget.content && widget.content.editor)) return;  // a text editor, not a notebook
    widget.__molabRun = true;
    var node = document.createElement("button");
    node.className = "molab-run-button";
    node.title = "Run this file - output appears in a console underneath (Shift+Enter runs just the current line)";
    node.innerHTML = PLAY + "<span>Run</span>";
    node.addEventListener("click", function () { runFile(app, widget, node); });
    var item = new Widget({ node: node });
    item.addClass("molab-run-item");
    widget.toolbar.insertItem(0, "molab-run", item);
  }

  function lockIfPackageFile(widget) {
    var context = widget && widget.context;
    if (!context || typeof context.path !== "string" || context.path.indexOf(PREFIX) !== 0) return;
    if (widget.__molabLocked) return;
    widget.__molabLocked = true;
    context.ready.then(function () {
      var editor = widget.content && widget.content.editor;
      if (editor && editor.setOption) editor.setOption("readOnly", true);
      // (changing title.label would make JupyterLab rename the file, so the tab gets a CSS tag instead)
      widget.title.className = ((widget.title.className || "") + " molab-readonly").trim();
      widget.title.caption = "Installed package code (read-only):\n" + context.path.slice(PREFIX.length) +
        "\nTo try changes, copy the code into a notebook.";
    });
  }

  function lockAll(app) {
    if (!app.shell.widgets) return;
    for (var widget of app.shell.widgets("main")) {
      lockIfPackageFile(widget);
      addRunButton(app, widget);
    }
  }

  var plugin = {
    id: "molab-tools:read-only-packages",
    description: "Run button for .py files; package code opened with Jump to definition is read-only",
    autoStart: true,
    activate: function (app) {
      var style = document.createElement("style");
      style.textContent = ".lm-TabBar-tab.molab-readonly .lm-TabBar-tabLabel::after" +
        "{content:' (read-only)';opacity:.65}" +
        ".molab-run-item{display:flex;align-items:center;padding:0 4px}" +
        ".molab-run-button{display:inline-flex;align-items:center;gap:5px;height:22px;padding:0 10px;" +
        "border:0;border-radius:11px;cursor:pointer;font:600 12px var(--jp-ui-font-family);color:#fff;" +
        "background:linear-gradient(90deg,#7c3aed,#a855f7)}" +
        ".molab-run-button:hover{filter:brightness(1.12);box-shadow:0 0 0 2px rgba(167,139,250,.35)}" +
        ".molab-run-button.molab-running{opacity:.6;cursor:progress}";
      document.head.appendChild(style);
      var run = function () { try { lockAll(app); } catch (e) { /* never break Molab */ } };
      if (app.shell.currentChanged) app.shell.currentChanged.connect(function () {
        // a hover tip left over from the tab you jumped away from
        document.querySelectorAll(".lsp-hover").forEach(function (n) { n.style.display = "none"; });
        run();
      });
      if (app.shell.layoutModified) app.shell.layoutModified.connect(run);
      app.restored.then(run);
    }
  };

  return {
    init: function (scope) {
      shareScope = scope || {};
    },
    get: function () {
      return shared("@lumino/widgets").then(function (widgets) {
        Widget = widgets.Widget;
      }, function () { /* no Run button, everything else still works */ }).then(function () {
        return function () {
          return { __esModule: true, default: [plugin] };
        };
      });
    }
  };
})();
