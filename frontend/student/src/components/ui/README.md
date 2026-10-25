# `frontend/student/src/components/ui/`

Small presentational primitives in the shadcn/ui style. They hold no state and
make no API calls. Each one wraps a native element, applies Tailwind classes,
and lets callers override them through `className`. Classes are merged with
`cn()` from `../../lib/utils`, so a caller's class wins over a conflicting
default.

| File | Exports | Variants |
|---|---|---|
| `button.tsx` | `Button` | `variant`: `default` (accent), `outline`, `ghost`, `destructive`; `size`: `sm`, `md`, `lg`. Disabled buttons fade and ignore clicks. |
| `badge.tsx` | `Badge` | `default` (accent), `success`, `warning`, `ai`, `outline`. Small uppercase labels. Used for OPEN/CLOSED status, categories and author role; `ai` (violet, with a sparkle icon) marks AI-generated posts. |
| `card.tsx` | `Card`, `CardHeader`, `CardContent` | No variants; header and content only add padding. |
| `input.tsx` | `Input` | Text input; border uses `line` so it meets 3:1 against the surface. |
| `textarea.tsx` | `Textarea` | Multi-line version of `Input`. |

## Notes

- **Colors come from semantic tokens only.** Components use utilities such
  as `bg-surface`, `text-muted`, `border-line` and `bg-accent`, defined as
  CSS variables in `src/index.css` (one block per theme) and mapped in
  `tailwind.config.ts`. Don't add raw palette classes (`bg-slate-800`,
  `text-indigo-300`); add or change a token instead.
- **Copies exist in the other apps.** `frontend/staff/src/components/ui/` and
  `frontend/admin/src/components/ui/` are byte-for-byte identical to this
  directory. Nothing is shared between apps, so a change here has to be
  repeated in the other two.
