# OnKar SRE — Diagram Branding Guidelines

## Color Palette

| Role | Hex Code | RGB | Usage |
|------|----------|-----|-------|
| **Maroon** | `#B5485D` | 181, 72, 93 | Starting blocks, layer container headers, title accents |
| **Maroon Dark** | `#9E3C50` | 158, 60, 80 | Stroke/border for maroon elements, infrastructure bar |
| **Orange** | `#E8732A` | 232, 115, 42 | Key deliverables, key technologies, robot icons |
| **Orange Dark** | `#D4691F` | 212, 105, 31 | Stroke/border for orange elements |
| **Cream** | `#FFF8F0` | 255, 248, 240 | Agent/process boxes, component boxes |
| **Cream Border** | `#E6D5C3` | 230, 213, 195 | Stroke/border for cream elements |
| **Peach Light** | `#FCE4D4` | 252, 228, 212 | Supporting details, dashed annotation boxes |
| **Text Dark** | `#333333` | 51, 51, 51 | Primary text on cream/light backgrounds |
| **Arrow Gray** | `#666666` | 102, 102, 102 | Connector arrows (main flow) |
| **Arrow Light** | `#999999` | 153, 153, 153 | Internal/secondary arrows within containers |
| **White** | `#FFFFFF` | 255, 255, 255 | Text on maroon/orange backgrounds, robot eyes |

---

## Element Styles

### Process Flow Diagram (Diagram 1)

| Element | Fill | Stroke | Font | Shape |
|---------|------|--------|------|-------|
| **Start Box** | Maroon `#B5485D` | `#9E3C50` | White, 13px, Bold | Rounded rect, arcSize=15 |
| **Agent Box** | Cream `#FFF8F0` | `#E6D5C3` | Dark `#333333`, 12px, Title bold | Rounded rect, arcSize=8 |
| **Deliverable Box** | Orange `#E8732A` | `#D4691F` | White, 11px, Bold | Rounded rect, arcSize=20 |
| **Final Deliverable** | Orange `#E8732A` | `#D4691F` | White, 12px, Bold | Rounded rect, shadow=1 |
| **Robot Icon** | Orange `#E8732A` | `#D4691F` | — | Composite: antenna ball + stem + head + eyes |
| **Gear Icon** | Cream `#FFF8F0` | `#E6D5C3` | Orange ⚙ emoji, 24px | Circle + text overlay |
| **Main Arrows** | — | Gray `#666666` | — | Orthogonal, strokeWidth=2, rounded |
| **Secondary Arrows** | — | Gray `#666666` | — | Orthogonal, strokeWidth=1.5, rounded |

### Technical Architecture HLD (Diagram 2)

| Element | Fill | Stroke | Font | Shape |
|---------|------|--------|------|-------|
| **Layer Container** | Maroon `#B5485D` | `#9E3C50` | White, 13px, Bold | Swimlane, startSize=35, arcSize=5 |
| **Component Box** | Cream `#FFF8F0` | `#E6D5C3` | Dark, 11px | Rounded rect, arcSize=12 |
| **Key Tech Box** | Orange `#E8732A` | `#D4691F` | White, 11-12px, shadow | Rounded rect, arcSize=12 |
| **Annotation Box** | Peach `#FCE4D4` | `#E6D5C3` | Dark/Maroon, 10px | Dashed border (5 3) |
| **Infrastructure Bar** | Dark Maroon `#9E3C50` | `#B5485D` | White, 11px | Rounded rect, full width |
| **Bidirectional Arrow** | — | Orange `#E8732A` | — | strokeWidth=2.5, both arrowheads |

---

## Typography

| Context | Size | Style |
|---------|------|-------|
| Diagram title | 16px | Bold, Maroon color |
| Container/Layer header | 13px | Bold, White on Maroon |
| Component title | 11-13px | Bold |
| Component description | 11px | Regular |
| Annotation/detail text | 9-10px | Italic |

---

## Robot Icon Construction

Each robot icon is built from basic shapes:

| Part | Shape | Size | Fill |
|------|-------|------|------|
| Antenna ball | Ellipse | 12×12 | Orange `#E8732A` |
| Antenna stem | Rectangle | 4×12 | Orange `#E8732A` |
| Head/body | Rounded rect | 46×32 | Orange `#E8732A` |
| Left eye | Ellipse | 8×8 | White `#FFFFFF` |
| Right eye | Ellipse | 8×8 | White `#FFFFFF` |
| Mouth/vent | Rectangle | 22×3 | White `#FFFFFF` |

---

## Legend Convention

| Swatch | Label |
|--------|-------|
| Cream box | Agentic Process / Component |
| Orange box | Key Deliverable / Key Technology |
| Peach dashed box | Supporting Detail |
| Maroon box | Layer Container |
