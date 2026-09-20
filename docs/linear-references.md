# Linear interface references

> Audience: UI contributors and maintainers.

The user explicitly wants Linear's typography, interface, animations, transitions, and scrolling as the design reference, while keeping this app's agent-coordination workflow distinct.

## Primary references

- [March 2026 interface refresh](https://linear.app/now/behind-the-latest-design-refresh): quieter navigation, compact tabs, smaller icons, softer separators, and warmer neutral default themes. Use its product screenshots as the current visual baseline.
- [2024 interface redesign](https://linear.app/now/how-we-redesigned-the-linear-ui): sidebar/header alignment, panel hierarchy, browser and Electron variations, light/dark surfaces, and the documented use of Inter for interface text and Inter Display for headings. Font use is documented here historically; verify against the current interface before claiming an exact match.

## Validation work still required

Inspect representative product interactions: list scrolling, opening and closing task details, menus, command search, navigation, and hover/focus/selection states. Record observable font sizes, weights, line heights, spacing, colors, radii, scroll containers, and transition timing/easing. Public articles do not establish exact current token values or scrolling and animation behavior; these must not be invented and labeled as Linear's values.

Compare the main team view and task detail against the reference at matching viewport sizes, in light and dark themes, with keyboard interaction and reduced motion. Keep shadcn components styled to the reference rather than accepting their defaults as the target.

## Approved direction update

The user requested a more minimal black theme: neutral black/gray surfaces, monochrome controls and avatars, compact rows, and removal of promotional banners and repeated introductory copy. Keep light mode available, but use the black theme as the default design reference. These are project design choices, not claimed exact Linear token values.
