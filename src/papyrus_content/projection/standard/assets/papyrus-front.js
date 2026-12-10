/* A newspaper front's side column (PPY-3c4b68; prominence_blocks.front_html). The CSS shows as many whole briefs as fit beside the main column; this fills the
   room left under the last brief that fits with words, not space: each shown brief's blurb, from the top, is shown whole (data-whole) when every shown brief
   still fits with it. Without the script the blurbs stay at three lines. A site whose card hook draws its own brief marks its blurb papyrus-brief-blurb. */
(function () {
  "use strict";
  var RAIL = ".papyrus-front-rail";
  var BLURB = ".papyrus-brief-blurb";

  function fits(rail, item) {
    var railBox = rail.getBoundingClientRect();
    var box = item.getBoundingClientRect();
    return box.left < railBox.right - 1 && box.bottom <= railBox.bottom + 1;
  }

  function fillRail(rail) {
    var blurbs = rail.querySelectorAll(BLURB);
    for (var i = 0; i < blurbs.length; i++) blurbs[i].removeAttribute("data-whole");
    var shown = Array.prototype.filter.call(rail.children, function (item) { return fits(rail, item); });
    if (!shown.length) return;
    var last = shown[shown.length - 1];
    for (var j = 0; j < shown.length; j++) {
      var blurb = shown[j].querySelector(BLURB);
      if (!blurb) continue;
      blurb.setAttribute("data-whole", "");
      if (!fits(rail, last)) blurb.removeAttribute("data-whole");   // too long to show whole here; a later, shorter one may fit
    }
  }

  function fillRails() {
    var rails = document.querySelectorAll(RAIL);
    for (var i = 0; i < rails.length; i++) fillRail(rails[i]);
  }

  var requested = false;
  function fillOnNextFrame() {
    if (requested) return;
    requested = true;
    window.requestAnimationFrame(function () {
      requested = false;
      fillRails();
    });
  }

  function setUp() {
    var mains = document.querySelectorAll(".papyrus-front-main");
    if (!mains.length) return;
    if (window.ResizeObserver) {
      var observer = new ResizeObserver(fillOnNextFrame);
      for (var i = 0; i < mains.length; i++) observer.observe(mains[i]);
    }
    window.addEventListener("resize", fillOnNextFrame);
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(fillOnNextFrame);
    fillRails();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", setUp);
  else setUp();
})();
