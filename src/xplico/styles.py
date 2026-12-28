"""Canonical typed Stripe Editorial palette and typography tokens."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SlabTone:
    """Semantic pastel palette for one isometric architectural slab."""

    name: str
    top: str
    left: str
    right: str
    accent: str
    ink: str


SLAB_TONES: dict[str, SlabTone] = {
    "mint": SlabTone(
        name="mint",
        top="#EFFAF3",
        left="#B7E4C7",
        right="#D1F2DC",
        accent="#059669",
        ink="#0F6938",
    ),
    "lavender": SlabTone(
        name="lavender",
        top="#F5F4FF",
        left="#C7C3FF",
        right="#E0DEFF",
        accent="#635BFF",
        ink="#3F37C9",
    ),
    "sky": SlabTone(
        name="sky",
        top="#F0F7FF",
        left="#B8DDFB",
        right="#D6EBFF",
        accent="#0284C7",
        ink="#0B4F8A",
    ),
    "rose": SlabTone(
        name="rose",
        top="#FFF1F2",
        left="#FECDD3",
        right="#FFE4E6",
        accent="#E11D48",
        ink="#B42334",
    ),
    "amber": SlabTone(
        name="amber",
        top="#FEFCE8",
        left="#FDE68A",
        right="#FEF3C7",
        accent="#D97706",
        ink="#92400E",
    ),
}
SLAB_TONES_DARK: dict[str, SlabTone] = {
    "mint": SlabTone(
        name="mint",
        top="#122B24",
        left="#0A1A15",
        right="#0E231D",
        accent="#34D399",
        ink="#A7F3D0",
    ),
    "lavender": SlabTone(
        name="lavender",
        top="#1E1B3A",
        left="#121026",
        right="#181530",
        accent="#818CF8",
        ink="#C7D2FE",
    ),
    "sky": SlabTone(
        name="sky",
        top="#0F2438",
        left="#081624",
        right="#0C1D2E",
        accent="#38BDF8",
        ink="#BAE6FD",
    ),
    "rose": SlabTone(
        name="rose",
        top="#2E1620",
        left="#1D0D14",
        right="#26121A",
        accent="#FB7185",
        ink="#FECDD3",
    ),
    "amber": SlabTone(
        name="amber",
        top="#2C2112",
        left="#1B140A",
        right="#241B0E",
        accent="#FBBF24",
        ink="#FDE68A",
    ),
}
SLAB_PALETTE = SLAB_TONES


def slab_tone(name: str, *, theme: str = "light") -> SlabTone:
    """The semantic slab palette entry named ``name`` for ``theme`` ('light' or 'dark')."""

    palette = SLAB_TONES_DARK if theme == "dark" else SLAB_TONES
    return palette.get(name, palette["sky"])


@dataclass(frozen=True, slots=True)
class EditorialPalette:
    """Canonical light Stripe Editorial palette and typography tokens."""

    name: str = "stripe-editorial"
    color_scheme: str = "light"
    sans: str = '"Plus Jakarta Sans", -apple-system, BlinkMacSystemFont, sans-serif'
    mono: str = '"JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, monospace'
    canvas: str = "#ffffff"
    canvas_soft: str = "#f6f9fc"
    hairline: str = "#e3e8ee"
    hairline_strong: str = "#cbd5e1"
    ink: str = "#0a2540"
    ink_2: str = "#273951"
    ink_mute: str = "#596980"
    primary: str = "#635bff"
    primary_deep: str = "#533afd"
    primary_tint: str = "rgba(99, 91, 255, 0.08)"
    part_blue: str = "#0b4f8a"
    part_blue_soft: str = "#f0f7ff"
    add_ink: str = "#0f6938"
    add_bg: str = "#eefaf3"
    del_ink: str = "#b42334"
    del_bg: str = "#fdf1f2"

    def css_custom_properties(self) -> dict[str, str]:
        """Return the canonical ``:root`` CSS custom property mapping."""
        return {
            "--canvas": self.canvas,
            "--canvas-soft": self.canvas_soft,
            "--hairline": self.hairline,
            "--hairline-strong": self.hairline_strong,
            "--ink": self.ink,
            "--ink-2": self.ink_2,
            "--ink-mute": self.ink_mute,
            "--primary": self.primary,
            "--primary-deep": self.primary_deep,
            "--primary-tint": self.primary_tint,
            "--part-blue": self.part_blue,
            "--part-blue-soft": self.part_blue_soft,
            "--add-ink": self.add_ink,
            "--add-bg": self.add_bg,
            "--del-ink": self.del_ink,
            "--del-bg": self.del_bg,
            "--sans": self.sans,
            "--mono": self.mono,
        }

    def css_root_block(self) -> str:
        """Render the canonical ``:root`` CSS declaration block."""
        lines = [f"  color-scheme: {self.color_scheme};"]
        lines.extend(f"  {key}: {value};" for key, value in self.css_custom_properties().items())
        return ":root {\n" + "\n".join(lines) + "\n}"

    def as_dict(self) -> dict[str, object]:
        """Serialize the palette for JSON inspection or downstream tooling."""
        return {
            "name": self.name,
            "color_scheme": self.color_scheme,
            "sans": self.sans,
            "mono": self.mono,
            "canvas": self.canvas,
            "canvas_soft": self.canvas_soft,
            "hairline": self.hairline,
            "hairline_strong": self.hairline_strong,
            "ink": self.ink,
            "ink_2": self.ink_2,
            "ink_mute": self.ink_mute,
            "primary": self.primary,
            "primary_deep": self.primary_deep,
            "primary_tint": self.primary_tint,
            "part_blue": self.part_blue,
            "part_blue_soft": self.part_blue_soft,
            "add_ink": self.add_ink,
            "add_bg": self.add_bg,
            "del_ink": self.del_ink,
            "del_bg": self.del_bg,
        }


STRIPE_EDITORIAL = EditorialPalette()
CSS_TOKENS: dict[str, str] = STRIPE_EDITORIAL.css_custom_properties()
