window.addEventListener("load", async () => {
  const frame = document.querySelector("iframe").contentWindow;
  const doc = frame.document;
  await doc.fonts.ready;
  const root = doc.documentElement;
  const problems = [];
  if (root.scrollWidth > frame.innerWidth + 1) problems.push("horizontal overflow " + root.scrollWidth);
  const limit = Number(document.getElementById("qhy-probe").dataset.height);
  if (limit && root.scrollHeight > limit + 1)
    problems.push("content height " + root.scrollHeight + " exceeds " + limit);
  for (const el of doc.body.querySelectorAll("*")) {
    if (!(el instanceof frame.HTMLElement) || !el.clientWidth) continue;
    const css = frame.getComputedStyle(el);
    for (const [axis, dim] of [["X","Width"],["Y","Height"]]) {
      if (["hidden","clip","auto","scroll"].includes(css["overflow"+axis]) &&
          el["scroll"+dim] > el["client"+dim]+1)
        problems.push(el.tagName + "." + el.className + " clipped on " + axis);
    }
  }
  document.documentElement.setAttribute("data-qhy-result", encodeURIComponent(problems.slice(0,5).join(", ") || "OK"));
});
