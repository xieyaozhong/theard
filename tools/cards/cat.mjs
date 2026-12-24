export const INK = '#2B2140';
const FUR = '#FFF9F0', ORANGE = '#F2A154', DARK = '#4A3F5C', PINK = '#F7A8A8';
// Head centred on 0,0, about 350 wide. mood: 'tired' | 'curious'
export function head(id, mood = 'tired') {
  const shape = 'M-170,-15 C-182,-105 -128,-150 -62,-150 L62,-150 C128,-150 182,-105 170,-15 C168,82 98,132 0,132 C-98,132 -168,82 -170,-15Z';
  const earL = 'M-164,-62 L-152,-206 Q-147,-226 -129,-215 L-44,-146Z', earR = 'M164,-62 L152,-206 Q147,-226 129,-215 L44,-146Z';
  const eye = x => mood === 'tired'
    ? `<path d="M${x - 25},-6 L${x + 25},-6 A25 26 0 0 1 ${x - 25},-6Z" fill="${INK}"/><path d="M${x - 33},-7 L${x + 33},-7" stroke="${INK}" stroke-width="8" stroke-linecap="round"/><circle cx="${x + 9}" cy="3" r="4.5" fill="#fff"/><path d="M${x - 17},32 Q${x},39 ${x + 17},32" stroke="${INK}" stroke-width="4" fill="none" stroke-linecap="round" opacity=".45"/>`
    : `<ellipse cx="${x}" cy="0" rx="21" ry="25" fill="${INK}"/><circle cx="${x + 7}" cy="-9" r="7.5" fill="#fff"/><circle cx="${x - 7}" cy="9" r="3.5" fill="#fff"/>`;
  return `<g stroke-linejoin="round">
    <clipPath id="${id}"><path d="${shape}"/></clipPath>
    <path d="${earL}" fill="${DARK}" stroke="${INK}" stroke-width="9"/><path d="${earR}" fill="${ORANGE}" stroke="${INK}" stroke-width="9"/>
    <path d="M-143,-108 L-139,-184 L-88,-142Z" fill="${PINK}"/><path d="M143,-108 L139,-184 L88,-142Z" fill="${PINK}"/>
    <path d="${shape}" fill="${FUR}"/>
    <g clip-path="url(#${id})"><path d="M-190,-170 L-52,-170 C-46,-112 -78,-66 -190,-58Z" fill="${DARK}"/><path d="M190,-170 L30,-170 C22,-92 52,-10 190,34Z" fill="${ORANGE}"/></g>
    <path d="${shape}" fill="none" stroke="${INK}" stroke-width="9"/>
    <ellipse cx="-108" cy="50" rx="25" ry="14" fill="${PINK}" opacity=".55"/><ellipse cx="108" cy="50" rx="25" ry="14" fill="${PINK}" opacity=".55"/>
    ${eye(-72)}${eye(72)}
    <path d="M-13,29 Q0,23 13,29 Q8,42 0,44 Q-8,42 -13,29Z" fill="#E98387" stroke="${INK}" stroke-width="4"/>
    <path d="${mood === 'tired' ? 'M-24,62 Q-12,70 0,54 Q12,70 24,62' : 'M-24,58 Q-12,76 0,56 Q12,76 24,58'}" fill="none" stroke="${INK}" stroke-width="6" stroke-linecap="round"/>
    <g stroke="${INK}" stroke-width="4.5" stroke-linecap="round" opacity=".8"><path d="M-122,28 L-196,12M-122,42 L-200,46M122,28 L196,12M122,42 L200,46"/></g>
  </g>`;
}
export const colours = { FUR, ORANGE, DARK, PINK };
