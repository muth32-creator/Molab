/* Molab colour themes: Molab Light, Molab Dark and Molab Space (Settings > Theme).
   Each one is a JupyterLab theme (Light or Dark) with Molab's colours on top; the colour
   files live in molab/config/static/molab-themes/. A tiny add-on written by hand. */
var _JUPYTERLAB;
(_JUPYTERLAB = _JUPYTERLAB || {})["molab-themes"] = (function () {
  "use strict";
  var shareScope = {};
  var LIGHT = "@jupyterlab/theme-light-extension/index.css";
  var DARK = "@jupyterlab/theme-dark-extension/index.css";
  var THEMES = [
    { name: "Molab Light", isLight: true, base: LIGHT, css: "molab-light.css" },
    { name: "Molab Dark", isLight: false, base: DARK, css: "molab-dark.css" },
    { name: "Molab Space", isLight: false, base: DARK, css: "molab-space.css" }
  ];

  function shared(name) {
    var versions = shareScope[name] || {};
    var keys = Object.keys(versions);
    if (!keys.length) return Promise.reject(new Error("Molab themes: " + name + " not found"));
    var pick = keys.filter(function (k) { return versions[k].loaded; })[0] || keys.sort().pop();
    return Promise.resolve(versions[pick].get()).then(function (factory) { return factory(); });
  }

  function baseUrl() {
    try {
      return JSON.parse(document.getElementById("jupyter-config-data").textContent).baseUrl || "/";
    } catch (e) {
      return "/";
    }
  }

  function plugin(apputils) {
    return {
      id: "molab-themes:themes",
      description: "Molab colour themes",
      autoStart: true,
      requires: [apputils.IThemeManager],
      activate: function (app, manager) {
        var folder = window.location.origin + baseUrl() + "static/molab-themes/";
        THEMES.forEach(function (t) {
          manager.register({
            name: t.name,
            displayName: t.name,
            isLight: t.isLight,
            themeScrollbars: true,
            load: function () {
              return manager.loadCSS(t.base).then(function () {
                return manager.loadCSS(folder + t.css);  // no ?v=: the browser re-checks it, so updates show up
              });
            },
            unload: function () {
              return Promise.resolve(undefined);
            }
          });
        });
      }
    };
  }

  return {
    init: function (scope) {
      shareScope = scope || {};
    },
    get: function () {
      return shared("@jupyterlab/apputils").then(function (apputils) {
        return function () {
          return { __esModule: true, default: [plugin(apputils)] };
        };
      });
    }
  };
})();
