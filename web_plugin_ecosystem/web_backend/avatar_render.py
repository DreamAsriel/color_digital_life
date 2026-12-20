"""角色形象渲染（程序化 SVG，用户可在角色-交互页替换为自定义模型）。"""
from __future__ import annotations

from life_state_flow.energy_emotion_flow import life_state


def avatar_svg() -> str:
    state = life_state.snapshot()
    color = state.get("emotion_color", "#8fb8ff")
    energy = float(state.get("energy", 80))
    sleeping = state.get("sleeping", False)
    glow = 0.25 + energy / 160.0
    eyes = ('<path d="M92 116 q8 6 16 0" stroke="#1a1f2e" stroke-width="3" fill="none"/>'
            '<path d="M132 116 q8 6 16 0" stroke="#1a1f2e" stroke-width="3" fill="none"/>') if sleeping else (
            '<circle cx="100" cy="116" r="6" fill="#1a1f2e"/><circle cx="140" cy="116" r="6" fill="#1a1f2e"/>'
            '<circle cx="102" cy="113" r="2" fill="#fff"/><circle cx="142" cy="113" r="2" fill="#fff"/>')
    mouth = ('<path d="M112 148 q8 6 16 0" stroke="#1a1f2e" stroke-width="3" fill="none"/>' if sleeping
             else '<path d="M112 144 q8 8 16 0" stroke="#1a1f2e" stroke-width="3" fill="none"/>')
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="240" height="240" viewBox="0 0 240 240">
  <defs>
    <radialGradient id="bg" cx="50%" cy="40%" r="70%">
      <stop offset="0%" stop-color="{color}" stop-opacity="0.35"/>
      <stop offset="100%" stop-color="#0b0e17" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="hair" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#2b3247"/><stop offset="100%" stop-color="#161b28"/>
    </linearGradient>
  </defs>
  <rect width="240" height="240" fill="#0b0e17"/>
  <circle cx="120" cy="110" r="96" fill="url(#bg)"/>
  <ellipse cx="120" cy="222" rx="66" ry="12" fill="{color}" opacity="{glow:.2f}"/>
  <path d="M56 96 q10 -54 64 -54 q54 0 64 54 q-6 -12 -22 -16 q-22 12 -42 12 q-20 0 -42 -12 q-16 4 -22 16z" fill="url(#hair)"/>
  <ellipse cx="120" cy="118" rx="44" ry="46" fill="#f6e7dc"/>
  <path d="M76 106 q4 -34 44 -34 q40 0 44 34 q-22 -20 -44 -20 q-22 0 -44 20z" fill="url(#hair)"/>
  {eyes}
  <ellipse cx="88" cy="136" rx="7" ry="4" fill="{color}" opacity="0.35"/>
  <ellipse cx="152" cy="136" rx="7" ry="4" fill="{color}" opacity="0.35"/>
  {mouth}
  <path d="M120 44 q10 8 0 18 q-10 -10 0 -18z" fill="{color}" opacity="0.6"/>
  <text x="120" y="196" text-anchor="middle" fill="#e8eeff" opacity="0.55" font-size="12" font-family="sans-serif">
    {state.get('emotion', '平静')} · {energy:.0f}%
  </text>
</svg>'''
