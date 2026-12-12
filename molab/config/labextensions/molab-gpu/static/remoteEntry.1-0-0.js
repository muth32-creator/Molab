/* Molab GPU meter: GPU use, GPU memory and temperature in the top bar, next to CPU and RAM.
   A tiny JupyterLab add-on written by hand (no build step). The numbers come from
   /molab/gpu, which asks the NVIDIA driver. Hidden when there is no NVIDIA GPU. */
var _JUPYTERLAB;
(_JUPYTERLAB = _JUPYTERLAB || {})["molab-gpu"] = (function () {
  "use strict";
  var shareScope = {};

  function shared(name) {
    var versions = shareScope[name] || {};
    var keys = Object.keys(versions);
    if (!keys.length) return Promise.reject(new Error("Molab GPU meter: " + name + " not found"));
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

  var STYLE =
    "#molab-gpu-meter{display:flex;align-items:center;gap:6px;padding:0 10px 0 4px;" +
    "font-size:var(--jp-ui-font-size1);color:var(--jp-ui-font-color1);white-space:nowrap;cursor:default}" +
    "#molab-gpu-meter .molab-gpu-bar{width:64px;height:12px;border:1px solid var(--jp-border-color0);" +
    "box-sizing:border-box;overflow:hidden}" +
    "#molab-gpu-meter .molab-gpu-fill{display:block;height:100%;width:0;background:var(--jp-brand-color1);" +
    "transition:width .4s}" +
    "#molab-gpu-meter.molab-gpu-hot .molab-gpu-fill{background:var(--jp-warn-color0)}";

  var plugin = {
    id: "molab-gpu:meter",
    description: "GPU use, memory and temperature in the top bar",
    autoStart: true,
    activate: function (app) {
      return shared("@lumino/widgets").then(function (lumino) {
        var style = document.createElement("style");
        style.textContent = STYLE;
        document.head.appendChild(style);

        var node = document.createElement("div");
        node.innerHTML =
          '<span>| GPU:</span><span class="molab-gpu-bar"><span class="molab-gpu-fill"></span></span>' +
          '<span class="molab-gpu-text">...</span>';
        var fill = node.querySelector(".molab-gpu-fill");
        var text = node.querySelector(".molab-gpu-text");
        var widget = new lumino.Widget({ node: node });
        widget.id = "molab-gpu-meter";
        widget.hide();
        app.shell.add(widget, "top", { rank: 1000 });

        var url = baseUrl() + "molab/gpu";
        var failures = 0;
        function tick() {
          fetch(url, { credentials: "same-origin", cache: "no-store" })
            .then(function (r) {
              if (!r.ok) throw new Error(String(r.status));
              return r.json();
            })
            .then(function (d) {
              failures = 0;
              if (!d.available || !d.gpus || !d.gpus.length) {
                widget.hide();
                return;
              }
              var g = d.gpus[0];
              var gb = function (mb) { return (mb / 1024).toFixed(1); };
              fill.style.width = Math.max(0, Math.min(100, g.util)) + "%";
              text.textContent = g.util + "% | VRAM: " + gb(g.mem_used) + "/" + gb(g.mem_total) + " GB" +
                (g.temp != null ? " | " + g.temp + "\u00b0C" : "");
              node.classList.toggle("molab-gpu-hot", g.temp != null && g.temp >= 85);
              node.title = d.gpus.map(function (x) {
                return x.name + "\nGPU use: " + x.util + "%\nGPU memory: " + x.mem_used + " of " + x.mem_total +
                  " MB" + (x.temp != null ? "\nTemperature: " + x.temp + " \u00b0C" : "");
              }).join("\n\n");
              widget.show();
            })
            .catch(function () {
              failures += 1;
            })
            .then(function () {
              setTimeout(tick, document.hidden ? 10000 : failures > 3 ? 15000 : 2000);
            });
        }
        tick();
      });
    }
  };

  return {
    init: function (scope) {
      shareScope = scope || {};
    },
    get: function (module) {
      return Promise.resolve(function () {
        return { __esModule: true, default: [plugin] };
      });
    }
  };
})();
