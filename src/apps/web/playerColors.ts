// The match roster is A1, A2, B1, B2. Changing ends never changes a player's slot.
const slots = ["--team-a", "--team-a-partner", "--team-b", "--team-b-partner"];
export const trackingColors = slots.map(name => `var(${name})`);

// Canvas needs resolved colors, unlike CSS and SVG. The workspace stays dark.
export function courtTrailColors() {
  const palette = getComputedStyle(document.documentElement);
  return slots.map(name => palette.getPropertyValue(name).trim());
}
