"""Generate a sharp Claude Sessions icon using SVG rendering."""
import os
import subprocess
import tempfile

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

SVG = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#1e1e2e"/>
      <stop offset="100%" stop-color="#11111b"/>
    </linearGradient>
    <linearGradient id="accent" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#e07a3a"/>
      <stop offset="100%" stop-color="#d96534"/>
    </linearGradient>
  </defs>

  <!-- Background -->
  <rect x="8" y="8" width="240" height="240" rx="44" fill="url(#bg)"/>

  <!-- Top bar accent -->
  <path d="M8 52 Q8 8 52 8 L204 8 Q248 8 248 52 L248 65 L8 65 Z" fill="url(#accent)"/>

  <!-- Terminal dots -->
  <circle cx="38" cy="36" r="8" fill="#ff5f57" opacity="0.9"/>
  <circle cx="62" cy="36" r="8" fill="#febc2e" opacity="0.9"/>
  <circle cx="86" cy="36" r="8" fill="#28c840" opacity="0.9"/>

  <!-- Prompt > -->
  <text x="42" y="170" font-family="Consolas,monospace" font-size="130" font-weight="bold" fill="#c6d0f5" opacity="0.95">&gt;</text>

  <!-- Cursor blink -->
  <rect x="155" y="105" width="12" height="70" rx="3" fill="#e07a3a" opacity="0.8">
    <animate attributeName="opacity" values="0.8;0.2;0.8" dur="1.2s" repeatCount="indefinite"/>
  </rect>

  <!-- Star favorite -->
  <polygon points="214,28 218,38 229,39 221,46 223,57 214,51 205,57 207,46 199,39 210,38"
           fill="#ffd43b" stroke="#f5c211" stroke-width="1"/>
</svg>'''


def svg_to_ico_pillow():
    """Render SVG to ICO via cairosvg or fallback to sharp Pillow drawing."""
    try:
        import cairosvg
        from PIL import Image
        import io

        png_data = cairosvg.svg2png(bytestring=SVG.encode(), output_width=256, output_height=256)
        img = Image.open(io.BytesIO(png_data)).convert("RGBA")
    except ImportError:
        from PIL import Image, ImageDraw, ImageFont
        import math

        SIZE = 512  # render at 2x for sharpness
        img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img, "RGBA")
        s = SIZE / 256  # scale factor

        # Background
        draw.rounded_rectangle([int(8*s), int(8*s), int(248*s), int(248*s)],
                               radius=int(44*s), fill=(17, 17, 27, 255))

        # Top bar
        draw.rounded_rectangle([int(8*s), int(8*s), int(248*s), int(65*s)],
                               radius=int(44*s), fill=(224, 122, 58, 255))
        draw.rectangle([int(8*s), int(45*s), int(248*s), int(65*s)],
                       fill=(224, 122, 58, 255))

        # Terminal dots
        for cx, color in [(38, (255, 95, 87)), (62, (254, 188, 46)), (86, (40, 200, 64))]:
            x, y, r = int(cx*s), int(36*s), int(8*s)
            draw.ellipse([x-r, y-r, x+r, y+r], fill=color + (230,))

        # Prompt >
        try:
            font = ImageFont.truetype("C:/Windows/Fonts/consola.ttf", int(130*s))
        except OSError:
            font = ImageFont.load_default()
        draw.text((int(42*s), int(72*s)), ">", fill=(198, 208, 245, 242), font=font)

        # Cursor
        draw.rounded_rectangle([int(155*s), int(105*s), int(167*s), int(175*s)],
                               radius=int(3*s), fill=(224, 122, 58, 204))

        # Star
        cx, cy, r = int(214*s), int(42*s), int(15*s)
        points = []
        for i in range(10):
            angle = math.pi / 2 + i * math.pi / 5
            ri = r if i % 2 == 0 else r * 0.45
            points.append((cx + ri * math.cos(angle), cy - ri * math.sin(angle)))
        draw.polygon(points, fill=(255, 212, 59, 255), outline=(245, 194, 17, 255))

        img = img.resize((256, 256), Image.LANCZOS)

    # Save ICO
    ico_path = os.path.join(BASE_DIR, "claude-sessions.ico")
    sizes = [16, 32, 48, 64, 128, 256]
    imgs = [img.resize((s, s), Image.LANCZOS) for s in sizes]
    imgs[0].save(ico_path, format="ICO", sizes=[(s, s) for s in sizes], append_images=imgs[1:])
    print(f"ICO: {ico_path}")

    # Favicon
    favicon = img.resize((64, 64), Image.LANCZOS)
    favicon.save(os.path.join(BASE_DIR, "favicon.png"))
    print(f"Favicon: {os.path.join(BASE_DIR, 'favicon.png')}")

    # Save SVG too
    svg_path = os.path.join(BASE_DIR, "logo.svg")
    with open(svg_path, "w", encoding="utf-8") as f:
        f.write(SVG)
    print(f"SVG: {svg_path}")


if __name__ == "__main__":
    svg_to_ico_pillow()
