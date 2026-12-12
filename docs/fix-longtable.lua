-- fix-longtable.lua
-- Removes the \def\LTcaptype{none} wrapper that pandoc 3.x adds,
-- which requires a 'none' counter that isn't available outside the
-- default template's $common.latex() partial.
function RawBlock(el)
  if el.format == "latex" then
    el.text = el.text:gsub("{\\def\\LTcaptype{none}%%[^\n]*\n", "")
    el.text = el.text:gsub("\n}%s*$", "")
  end
  return el
end
