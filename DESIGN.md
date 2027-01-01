---
name: Tapsey Chat Workspace
description: A quiet monochrome career chat workspace with near-black actions and simple light or dark surfaces.
colors:
  action: "#111111"
  action-hover: "#2b2b2b"
  workspace-ink: "#111111"
  ink-secondary: "#525252"
  ink-muted: "#737373"
  canvas: "#f7f7f7"
  surface: "#ffffff"
  surface-subtle: "#f2f2f2"
  border: "#e6e6e6"
  border-strong: "#cfcfcf"
  success: "#247b46"
  success-soft: "#e2f1e7"
  warning: "#785900"
  warning-soft: "#fff3c2"
  danger: "#a92f2f"
  danger-soft: "#f7e2e2"
typography:
  title:
    fontFamily: "Arial, Helvetica, sans-serif"
    fontSize: "1.25rem"
    fontWeight: 650
    lineHeight: 1.3
    letterSpacing: "-0.02em"
  body:
    fontFamily: "Arial, Helvetica, sans-serif"
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.6
    letterSpacing: "0"
  label:
    fontFamily: "Arial, Helvetica, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 600
    lineHeight: 1.4
    letterSpacing: "0"
  meta:
    fontFamily: "Arial, Helvetica, sans-serif"
    fontSize: "0.75rem"
    fontWeight: 600
    lineHeight: 1.4
    letterSpacing: "0.01em"
rounded:
  brand: "9px"
  control: "10px"
  field: "12px"
  container: "14px"
  panel: "16px"
  pill: "9999px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "24px"
  xxl: "32px"
  section: "48px"
  page: "64px"
components:
  button-primary:
    backgroundColor: "{colors.action}"
    textColor: "{colors.surface}"
    rounded: "{rounded.control}"
    padding: "12px 20px"
    height: "44px"
  button-dark:
    backgroundColor: "{colors.workspace-ink}"
    textColor: "{colors.surface}"
    rounded: "{rounded.control}"
    padding: "12px 20px"
    height: "44px"
  button-secondary:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.workspace-ink}"
    rounded: "{rounded.control}"
    padding: "12px 20px"
    height: "44px"
  chip-status:
    backgroundColor: "{colors.surface-subtle}"
    textColor: "{colors.ink-secondary}"
    rounded: "{rounded.pill}"
    padding: "5px 10px"
    height: "28px"
  input:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.workspace-ink}"
    rounded: "{rounded.field}"
    padding: "12px 14px"
    height: "44px"
---

## Palette and system

Tapsey uses a quiet monochrome system: near-white canvas, white surfaces, near-black ink, and gray borders. Primary actions are black with white text in light mode, and inverted in dark mode. `frontend/tokens.css` is the implementation source for these colors. Chat, jobs, résumé, evaluations, applications, memory, and sign-in share this system. The `--tal-yellow` token name remains as the action color.

## App system

- **Genre:** quiet and direct.
- **Macrostructure:** one app shell. A left sidebar holds New chat, Jobs, Applications, Résumé, Memory, chat history, and the account menu. The main column holds the current task. Chat uses a centered thread and a bottom composer.
- **Typography:** Arial for titles and body; system mono only for technical identifiers. Headings stay upright and modest.
- **Spacing:** named 4-point scale in `frontend/tokens.css`.
- **Motion:** short transform and opacity transitions; reduced motion removes spatial movement.
- **Primary action:** one black action with white text in light mode; inverted in dark mode.
- **Secondary action:** a light surface with a rule-color border.
- **Shared:** wordmark, palette, typography, focus treatment, and button voice.
- **Variation:** list and form pages keep their own density; they do not invent a second navigation.

## Exports

`frontend/tokens.css` is the complete CSS export. Other consumers can use these anchors:

```css
@theme {
  --color-sunshine: #111111;
  --color-near-black: #111111;
  --color-soft-yellow: #f2f2f2;
  --color-warm-cream: #ffffff;
}
```

```json
{
  "color": {
    "action": { "$type": "color", "$value": "#111111" },
    "nearBlack": { "$type": "color", "$value": "#111111" },
    "canvas": { "$type": "color", "$value": "#f7f7f7" },
    "surface": { "$type": "color", "$value": "#ffffff" }
  }
}
```

For shadcn/ui, map `--primary` to `#111111`, `--primary-foreground` to `#ffffff`, `--background` to `#f7f7f7`, and `--foreground` to `#111111`. Dark surfaces use `#0d0d0d` with `#f5f5f5` foreground, and primary actions invert to `#f5f5f5` with `#111111` text.

## Overview

Tapsey is a career chat workspace. A job seeker opens a conversation, attaches a résumé when they want grounded answers, and uses the same sidebar to reach jobs, applications, résumé review, and memory. The interface should feel familiar and easy to navigate. Proof stays visible in the work itself; decoration stays out of the way.

The layout follows a simple chat-app pattern: history on the left, the current task in the center, and the composer at the bottom of chat. Tapsey keeps its own name, monochrome action color, and evidence language. It does not copy another product's branding or proprietary assets.

Key characteristics:

- One map: every signed-in screen uses the same sidebar and mobile drawer.
- Chat first: New chat, history, and the composer are always available.
- Quiet pages: each list or form has one short title, then the real content.
- Proof-first where evidence appears: exact source text, provenance, conflicts, and uncertainty stay visible.
- Restrained color: black or inverted white marks the next action; semantic colors communicate verification status.
- Flat surfaces: borders, dividers, and tonal fills create structure without decorative depth.
- Progressive disclosure: advanced job filters and analysis details stay collapsed until needed.
- Responsive by structure: desktop uses a ~260px sidebar; mobile uses a drawer without shrinking touch targets.
- Honest motion: only progress, state changes, and direct manipulation animate. Standard transitions use 180ms with cubic-bezier(0.16, 1, 0.3, 1); reduced-motion preferences receive near-instant state changes.

## Colors

**Accent Rule.** The only default accent is the monochrome action color: `#111111` in light mode and `#f5f5f5` in dark mode. Use it for the single primary action, New chat, the brand tile, sign-in, and send. Hover uses `#2b2b2b` in light mode and `#e5e5e5` in dark mode. Text on the action uses `--tal-on-accent`. Do not introduce yellow, cream, or warm poster colors.

**Surface Rule.** Light mode uses a near-white canvas (#f7f7f7), white surfaces, and near-black text. Dark mode uses near black (#0d0d0d) with light text. The sidebar is a quiet adjacent surface, not a poster. Borders separate content without shadow.

**Semantic Evidence Rule.** Success (#247b46) with Success Soft (#e2f1e7) means verified. Warning (#785900) with Warning Soft (#fff3c2) means adjacent, incomplete, or needs review. Danger (#a92f2f) with Danger Soft (#f7e2e2) means conflict or unsupported. Always pair color with a label or icon; color alone cannot carry evidence meaning.

Aim for WCAG AA contrast for all normal text. On the action color, use `--tal-on-accent`.

## Typography

**One Family Rule.** Arial with Helvetica and system sans-serif fallbacks is the UI family. System mono is reserved for technical identifiers, structured payloads, or developer-facing diagnostics.

**Quiet Hierarchy Rule.** Page titles are about 1.25rem to 1.5rem, weight 650. Body text is 1rem/400 with a 1.6 line-height. Labels are 0.875rem/600. Metadata is 0.75rem/600. Keep chat measure near 720px. Sentence case is the default. Avoid all-caps UI labels except tiny technical status markers where scanning materially improves.

## Elevation

Tapsey is flat by default. Create hierarchy in this order: canvas change, surface change, border, divider, then spacing. Do not use gradients, glass effects, glowing edges, or floating card shadows in the core product.

Focus is visible and consistent: use a 2px Workspace Ink outline with a 3px offset on light surfaces, and a 2px light outline with a 3px offset on dark surfaces.

## Components

**Brand mark.** A compact tile with a `T` on the action color and a 9px radius, paired with the Tapsey wordmark in the sidebar.

**Primary action.** Action-color background, `--tal-on-accent` text, 10px radius, minimum 44px height. One primary action per region.

**Secondary action.** Surface background, Workspace Ink text, 1px Border, 10px radius, and minimum 44px height.

**Navigation.** The desktop sidebar is about 260px wide and collapsible. Primary destinations are Jobs, Applications, Résumé, and Memory. Evaluate job is reached from Jobs or Résumé. Active rows use `aria-current="page"`. Below 768px, the sidebar becomes a drawer.

**Chat.** Empty chat shows a short greeting, three starter prompts, and the composer. Messages sit in a readable column. The composer stays at the bottom.

**Composer.** A quiet bottom-pinned bar in a readable ~720px column. Use a 1px border, compact padding, and a refined radius. Empty state stays one row: attach, message field, and send sit inside the bar. Attach and send are 44px controls; send is the one strong action when a message can be sent, and stays quiet when disabled. Attach a PDF or DOCX résumé, type a message, send with Enter, and use Shift+Enter for a new line. Accepted file types and limits stay available through the attach control.

**Status chip.** Fully rounded, 28px high, and paired with text. Keep chips short.

**Evidence list.** Divider-separated rows with the claim, status, and exact source quote. Corrections appear inline.

**Loading, empty, and error states.** Empty states explain the next action. Errors name what failed, preserve user input, and offer retry.

## Do's and Don'ts

Do:

- Keep the same sidebar on every signed-in screen.
- Lead with the current task, not a slogan.
- Show exact source text, source location, verification state, conflicts, and unknowns when evidence is on screen.
- Use one monochrome primary action per region and preserve at least 44px touch targets.
- Keep labels outside fields, keyboard focus visible, and interactions usable without color alone.
- Preserve user input across retries and make corrections reversible.
- Use responsive structural changes at 768px rather than shrinking the desktop UI.

Don't:

- Give each route its own navigation or poster header.
- Copy another product's branding, proprietary assets, or distinctive marks.
- Reveal or simulate private chain-of-thought.
- Fabricate job URLs, match scores, metrics, testimonials, résumé changes, or download capability.
- Hide unsupported claims behind confidence badges or decorative analytics.
- Use gradients, glassmorphism, glow, excessive shadows, oversized rounding, or a card around every sentence.
- Allow multiple primary calls to action to compete.
- Remove provenance when condensing content for mobile.
