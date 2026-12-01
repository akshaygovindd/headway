/**
 * Puts the 24 h / 7 d choice of a line page in the URL (`#7d`), so a 7-day view can be linked and
 * survives a reload. The toggle itself stays two CSS-only radios; this is a few lines of inline
 * script, not a client component (the client-JS budget test counts those), and without it the toggle
 * works as before, only the address stays plain.
 */
export const WINDOW_HASH_SCRIPT =
  '(function(){var a=document.getElementById("win-24"),b=document.getElementById("win-7");if(!a||!b)return;' +
  'if(location.hash==="#7d"){b.checked=true}' +
  'function s(){history.replaceState(null,"",b.checked?"#7d":location.pathname+location.search)}' +
  'a.addEventListener("change",s);b.addEventListener("change",s);' +
  'addEventListener("hashchange",function(){b.checked=location.hash==="#7d";a.checked=!b.checked})})()';

export function WindowHash() {
  return <script dangerouslySetInnerHTML={{ __html: WINDOW_HASH_SCRIPT }} />;
}
