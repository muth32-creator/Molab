/* Molab tools: package code opened with "Jump to definition" (Ctrl+B) is shown read-only.
   Those files belong to installed packages (prettytable, torch, ...); editing them would
   change the package for every notebook, so the editor is locked and the tab says
   "(read-only)". Molab's server refuses to save them as well.
   A tiny JupyterLab add-on written by hand (no build step). */
var _JUPYTERLAB;
(_JUPYTERLAB = _JUPYTERLAB || {})["molab-tools"] = (function () {
  "use strict";
  var PREFIX = ".lsp_symlink/";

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
    for (var widget of app.shell.widgets("main")) lockIfPackageFile(widget);
  }

  var plugin = {
    id: "molab-tools:read-only-packages",
    description: "Package code opened with Jump to definition is read-only",
    autoStart: true,
    activate: function (app) {
      var style = document.createElement("style");
      style.textContent = ".lm-TabBar-tab.molab-readonly .lm-TabBar-tabLabel::after" +
        "{content:' (read-only)';opacity:.65}";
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
    init: function () {},
    get: function () {
      return Promise.resolve(function () {
        return { __esModule: true, default: [plugin] };
      });
    }
  };
})();
