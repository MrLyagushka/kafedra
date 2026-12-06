"""Blender: процедурные книги по массиву BOOKS (порт Books.jsx) → прозрачный WebP.

Запуск (всё через nix-shell, глобально ничего не ставится):
  nix-shell -p blender librsvg dejavu_fonts --run \
    "blender --background --python scripts/gen_books.py -- --only 0"

Книга: скруглённый корешок (дуга + bevel), блок страниц со свесом обложки,
матовая бумага с зерном (noise→bump), тиснение заголовка (extrude+bevel),
деко — SVG из Books.jsx → PNG (rsvg-convert) → текстура-плоскость.
Рендер: Cycles, 1024x1536 @2x, film transparent → альфа только силуэт книги,
без контактной тени (тень давала ложное ощущение света снизу-справа).
Ракурс повторяет CSS: rotateY(24deg), perspective.
"""
import bmesh
import bpy
import glob
import math
import os
import subprocess
import sys
import tempfile
from mathutils import Vector

BOOKS = [
    {"t": "Математика", "s": "Профильный уровень", "bg": "#013eb0", "fg": "#f4f3ef", "deco": "bauhaus"},
    {"t": "Физика", "s": "Механика и поля", "bg": "#000621", "fg": "#7fd4ff", "deco": "grid"},
    {"t": "Химия", "s": "Органика и неорганика", "bg": "#076368", "fg": "#eafaf5", "deco": "flask"},
    {"t": "Английский", "s": "Grammar & Speaking", "bg": "#c62420", "fg": "#f7f1e6", "deco": "letters"},
    {"t": "История", "s": "От Руси до империи", "bg": "#7f7263", "fg": "#f2ecde", "deco": "column"},
    {"t": "Информатика", "s": "Алгоритмы и код", "bg": "#0c0b0b", "fg": "#5fd39a", "deco": "binary"},
    {"t": "Литература", "s": "Золотой век", "bg": "#170402", "fg": "#e8c268", "deco": "quote"},
    {"t": "Биология", "s": "Клетка и организм", "bg": "#0a291c", "fg": "#cfe8c9", "deco": "leaf"},
    {"t": "География", "s": "Материки и океаны", "bg": "#021f42", "fg": "#e8d9a8", "deco": "globe"},
    {"t": "Обществознание", "s": "Право и экономика", "bg": "#494e68", "fg": "#f2f1ed", "deco": "scales"},
    {"t": "Русский язык", "s": "Орфография и пунктуация", "bg": "#f4f3ef", "fg": "#16120d", "deco": "quill"},
    {"t": "Экономика", "s": "Спрос и предложение", "bg": "#ae4716", "fg": "#fbe9d2", "deco": "chart"},
    {"t": "Геометрия", "s": "Планиметрия", "bg": "#195433", "fg": "#e9f2e4", "deco": "compass"},
    {"t": "Астрономия", "s": "Звёзды и галактики", "bg": "#09150b", "fg": "#b8acd3", "deco": "moon"},
    {"t": "Французский", "s": "Le français", "bg": "#b8acd3", "fg": "#1d1630", "deco": "letters"},
    {"t": "Подготовка к школе", "s": "Первые шаги", "bg": "#f7d547", "fg": "#16120d", "deco": "sun"},
]


def deco_svg(kind, fg):
    o = 'opacity=".5"'
    grid = "".join(f'<line x1="0" y1="{40 + i * 24}" x2="140" y2="{40 + i * 24}"/>' for i in range(9)) + \
           "".join(f'<line x1="{10 + i * 24}" y1="40" x2="{10 + i * 24}" y2="232"/>' for i in range(6))
    sun = "".join(
        f'<line x1="{70 + math.cos(i * math.pi / 4) * 40:.2f}" y1="{128 + math.sin(i * math.pi / 4) * 40:.2f}" '
        f'x2="{70 + math.cos(i * math.pi / 4) * 52:.2f}" y2="{128 + math.sin(i * math.pi / 4) * 52:.2f}"/>'
        for i in range(8))
    svgs = {
        "bauhaus": f'<circle cx="70" cy="120" r="46" fill="{fg}" {o}/><path d="M18 200a44 44 0 0188 0z" fill="{fg}" opacity=".32"/><rect x="20" y="60" width="34" height="34" fill="{fg}" opacity=".28"/>',
        "grid": f'<g stroke="{fg}" stroke-width=".7" opacity=".4">{grid}</g><circle cx="82" cy="136" r="26" fill="none" stroke="{fg}" stroke-width="1.6" opacity=".9"/>',
        "flask": f'<path d="M58 70h24M62 70v40l-24 66a10 10 0 009 14h46a10 10 0 009-14l-24-66V70" fill="none" stroke="{fg}" stroke-width="2" opacity=".75"/><circle cx="62" cy="168" r="5" fill="{fg}" opacity=".6"/><circle cx="80" cy="178" r="3.6" fill="{fg}" opacity=".6"/>',
        "letters": f'<text x="20" y="150" font-family="Georgia,serif" font-size="88" fill="{fg}" opacity=".55">Aa</text><text x="76" y="205" font-family="Georgia,serif" font-size="44" fill="{fg}" opacity=".35">Bb</text>',
        "column": f'<g stroke="{fg}" stroke-width="2" opacity=".65" fill="none"><path d="M40 80h60M44 92h52M48 92v90M62 92v90M78 92v90M92 92v90M40 182h60M34 194h72"/></g>',
        "binary": f'<g font-family="monospace" font-size="13" fill="{fg}" opacity=".5"><text x="18" y="80">01001 10110</text><text x="18" y="104">11010 00101</text><text x="18" y="128">00111 01001</text><text x="18" y="152">10010 11100</text><text x="18" y="176">01101 00011</text></g>',
        "quote": f'<text x="16" y="165" font-family="Georgia,serif" font-size="150" fill="{fg}" opacity=".5">«</text><text x="62" y="215" font-family="Georgia,serif" font-size="150" fill="{fg}" opacity=".3">»</text>',
        "leaf": f'<path d="M70 60c34 26 34 84 0 122-34-38-34-96 0-122z" fill="none" stroke="{fg}" stroke-width="2" opacity=".7"/><path d="M70 70v104M70 96l18-14M70 120l-18-14M70 144l18-14" stroke="{fg}" stroke-width="1.4" opacity=".55" fill="none"/>',
        "globe": f'<circle cx="70" cy="130" r="48" fill="none" stroke="{fg}" stroke-width="1.8" opacity=".7"/><ellipse cx="70" cy="130" rx="22" ry="48" fill="none" stroke="{fg}" stroke-width="1.2" opacity=".5"/><path d="M24 114h92M24 146h92" stroke="{fg}" stroke-width="1.2" opacity=".5"/>',
        "scales": f'<g stroke="{fg}" stroke-width="2" fill="none" opacity=".7"><path d="M70 70v100M40 170h60M30 92h80M30 92l-14 34a16 16 0 0032 0zM110 92l-14 34a16 16 0 0032 0z"/></g>',
        "swiss": f'<g fill="{fg}" opacity=".8"><rect x="20" y="70" width="10" height="110"/><rect x="38" y="70" width="10" height="110" opacity=".55"/><rect x="56" y="70" width="10" height="110" opacity=".3"/><circle cx="102" cy="96" r="18"/></g>',
        "quill": f'<path d="M98 48C72 62 54 100 46 140C64 128 88 96 98 48z" fill="{fg}" opacity=".3"/><g stroke="{fg}" fill="none"><path d="M98 48C76 74 60 106 46 140" stroke-width="1.8" opacity=".75"/><path d="M46 140l-4 12 11-5" stroke-width="1.6" opacity=".7"/></g><circle cx="38" cy="160" r="4.5" fill="{fg}" opacity=".6"/>',
        "chart": f'<g stroke="{fg}" stroke-width="2" fill="none" opacity=".75"><path d="M24 180V70M24 180h96"/><path d="M34 160l24-30 20 14 34-52" stroke-width="2.4"/></g><circle cx="112" cy="92" r="4.5" fill="{fg}" opacity=".85"/>',
        "compass": f'<circle cx="70" cy="128" r="46" fill="none" stroke="{fg}" stroke-width="1.8" opacity=".7"/><path d="M70 82v92M24 128h92" stroke="{fg}" stroke-width="1" opacity=".4"/><path d="M70 128l30-30" stroke="{fg}" stroke-width="2.2" opacity=".85"/>',
        "moon": f'<g fill="{fg}" opacity=".75"><circle cx="34" cy="120" r="12"/><circle cx="70" cy="120" r="12" opacity=".55"/><circle cx="106" cy="120" r="12" opacity=".3"/></g><path d="M22 160h96" stroke="{fg}" stroke-width="1" opacity=".4"/>',
        "sun": f'<circle cx="70" cy="128" r="30" fill="{fg}" opacity=".55"/><g stroke="{fg}" stroke-width="2.4" opacity=".6">{sun}</g>',
    }
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1536" viewBox="0 0 140 240" '
            f'preserveAspectRatio="none">{svgs.get(kind, "")}</svg>')


def hex_rgb(h):
    n = int(h[1:], 16)
    return tuple(((n >> 16 & 255) / 255, (n >> 8 & 255) / 255, (n & 255) / 255))


def srgb_lin(c):
    return tuple(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in c)


def mix(a, b, k):
    return tuple(a[i] * (1 - k) + b[i] * k for i in range(3))


def font_path(name):
    env = os.environ.get("FONT_" + name.upper())
    if env:
        return env
    hits = glob.glob(f"/nix/store/*dejavu-fonts*/share/fonts/truetype/DejaVu{name}.ttf")
    if not hits:
        raise RuntimeError(f"DejaVu{name}.ttf не найден (nix-shell -p dejavu_fonts)")
    return hits[0]


def mat_paper(name, rgb, rough=0.62, grain=0.06):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*srgb_lin(rgb), 1)
    bsdf.inputs["Roughness"].default_value = rough
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 900
    noise.inputs["Detail"].default_value = 3
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = grain
    bump.inputs["Distance"].default_value = 0.0005
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def mat_pages():
    m = bpy.data.materials.new("pages")
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = 0.9
    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.wave_type = "BANDS"
    wave.bands_direction = "Y"
    wave.inputs["Scale"].default_value = 600
    wave.inputs["Distortion"].default_value = 1.5
    wave.inputs["Detail"].default_value = 2
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (*srgb_lin(hex_rgb("#d8d0be")), 1)
    ramp.color_ramp.elements[1].color = (*srgb_lin(hex_rgb("#efe9db")), 1)
    nt.links.new(wave.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.15
    bump.inputs["Distance"].default_value = 0.0004
    nt.links.new(wave.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def mat_deco(png):
    m = bpy.data.materials.new("deco")
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = 0.65
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(png)
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
    return m


def link_obj(ob):
    bpy.context.collection.objects.link(ob)
    return ob


def mesh_obj(name, verts, faces, mat):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    ob = link_obj(bpy.data.objects.new(name, me))
    ob.data.materials.append(mat)
    return ob


def add_bevel(ob, width, segments=2, angle=40):
    b = ob.modifiers.new("bevel", "BEVEL")
    b.width = width
    b.segments = segments
    b.limit_method = "ANGLE"
    b.angle_limit = math.radians(angle)
    return b


def smooth(ob):
    for p in ob.data.polygons:
        p.use_smooth = True
    try:
        bpy.context.view_layer.objects.active = ob
        bpy.ops.object.shade_auto_smooth(angle=math.radians(35))
    except Exception:
        pass


def build_cover(mat, W, H, D, ct):
    """Обложка: профиль front→дуга корешка→back, extrude по Z, solidify внутрь."""
    R = D / 2
    prof = [(W, -R), (R, -R)]
    for i in range(1, 24):
        a = -math.pi / 2 - i * math.pi / 24
        prof.append((R + R * math.cos(a), R * math.sin(a)))
    prof += [(R, R), (W, R)]
    verts = [(x, y, 0) for x, y in prof] + [(x, y, H) for x, y in prof]
    n = len(prof)
    # winding так, чтобы нормали открытого профиля смотрели НАРУЖУ:
    # solidify offset=-1 наращивает толщину внутрь, иначе текст/деко окажутся в теле обложки
    faces = [(i, n + i, n + i + 1, i + 1) for i in range(n - 1)]
    ob = mesh_obj("cover", verts, faces, mat)
    sol = ob.modifiers.new("solid", "SOLIDIFY")
    sol.thickness = ct
    sol.offset = -1
    sol.use_rim = True
    add_bevel(ob, 0.003, 2)
    smooth(ob)
    return ob


def build_pages(mat, W, H, D, ct, oh):
    R = D / 2
    x0, x1 = R * 0.55, W - oh
    y = R - ct - 0.004
    verts = [(x0, -y, oh), (x1, -y, oh), (x1, y, oh), (x0, y, oh),
             (x0, -y, H - oh), (x1, -y, H - oh), (x1, y, H - oh), (x0, y, H - oh)]
    faces = [(0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)]
    ob = mesh_obj("pages", verts, faces, mat)
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(ob.data)
    bm.free()
    add_bevel(ob, 0.002, 2)
    smooth(ob)
    return ob


def add_text(body, font, size, x, z, y, mat, extrude=0.0004, bevel=0.0, max_w=None):
    cu = bpy.data.curves.new("txt", "FONT")
    cu.body = body
    cu.font = font
    cu.size = size
    cu.extrude = extrude
    cu.bevel_depth = bevel
    cu.bevel_resolution = 2
    ob = link_obj(bpy.data.objects.new("txt", cu))
    ob.rotation_euler = (math.pi / 2, 0, 0)
    ob.location = (x, y, z)
    ob.data.materials.append(mat)
    bpy.context.view_layer.update()
    if max_w and ob.dimensions.x > max_w:
        cu.size = size * max_w / ob.dimensions.x
    return ob


def build_book(b, idx, out_dir, tmp):
    W, H, D = 1.0, 1.5, 0.16
    ct, oh, R = 0.018, 0.012, 0.08
    bg, fg = hex_rgb(b["bg"]), hex_rgb(b["fg"])
    cover_m = mat_paper(f"cover{idx}", bg)
    pages_m = mat_pages()
    emboss_m = mat_paper(f"emboss{idx}", fg, rough=0.38, grain=0.02)
    build_cover(cover_m, W, H, D, ct)
    build_pages(pages_m, W, H, D, ct, oh)

    svg = os.path.join(tmp, f"deco{idx}.svg")
    png = os.path.join(tmp, f"deco{idx}.png")
    with open(svg, "w") as f:
        f.write(deco_svg(b["deco"], b["fg"]))
    subprocess.run(["rsvg-convert", "-w", "1024", "-h", "1536", "-o", png, svg], check=True)
    me = bpy.data.meshes.new("deco")
    me.from_pydata([(0, 0, 0), (W, 0, 0), (W, 0, H), (0, 0, H)], [], [(0, 1, 2, 3)])
    me.update()
    uv = me.uv_layers.new().data
    for i, uvco in enumerate([(0, 0), (1, 0), (1, 1), (0, 1)]):
        uv[i].uv = uvco
    ob = link_obj(bpy.data.objects.new("deco", me))
    ob.location = (0, -R - 0.0012, 0)
    ob.data.materials.append(mat_deco(png))

    serif = bpy.data.fonts.load(font_path("Serif"))
    sans = bpy.data.fonts.load(font_path("Sans"))
    y = -R - 0.0005
    add_text("КАФЕДРА · КУРС", sans, 0.052, 0.085, H - 0.16, y,
             mat_paper(f"cs{idx}", mix(bg, fg, 0.85), rough=0.6, grain=0.0))
    fs = 0.125 if len(b["t"]) > 13 else 0.155
    add_text(b["t"], serif, fs, 0.085, 0.36, y, emboss_m, extrude=0.006, bevel=0.0015, max_w=0.84)
    add_text(b["s"], sans, 0.055, 0.085, 0.20, y,
             mat_paper(f"ca{idx}", mix(bg, fg, 0.75), rough=0.6, grain=0.0), max_w=0.84)

    # свет: мягкий ключ слева-сверху + заполнение справа
    for name, loc, size, energy in [
            ("key", (-2.2, -3.2, 3.2), 2.5, 150),
            ("fill", (2.6, -2.2, 1.4), 2.0, 40),
            ("top", (0.4, -1.0, 4.2), 3.0, 30)]:
        ld = bpy.data.lights.new(name, "AREA")
        ld.size = size
        ld.energy = energy
        lo = link_obj(bpy.data.objects.new(name, ld))
        lo.location = loc
        lo.rotation_euler = (Vector((W / 2, 0, H / 2)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()

    # камера = CSS rotateY(24deg) + лёгкий взгляд сверху (perspective 1200px)
    cam_d = bpy.data.cameras.new("cam")
    cam = link_obj(bpy.data.objects.new("cam", cam_d))
    az, el, dist = math.radians(24), math.radians(6), 6.5
    target = Vector((W / 2, 0, H * 0.52))
    cam.location = target + dist * Vector((-math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el), math.sin(el)))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam_d.sensor_fit = "HORIZONTAL"
    cam_d.lens = 36 * dist / 1.30
    bpy.context.scene.camera = cam


def render(idx, out_dir, samples, scale, preview):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.05
    scene.cycles.use_denoising = True
    scene.render.resolution_x = 1024
    scene.render.resolution_y = 1536
    scene.render.resolution_percentage = 100 * scale
    scene.render.film_transparent = True
    scene.view_settings.view_transform = "Standard"
    scene.world = bpy.data.worlds.new("world")
    scene.world.use_nodes = True
    scene.world.node_tree.nodes["Background"].inputs[0].default_value = (0.35, 0.35, 0.35, 1)
    scene.world.node_tree.nodes["Background"].inputs[1].default_value = 0.3
    os.makedirs(out_dir, exist_ok=True)
    bpy.ops.render.render()
    img = bpy.data.images["Render Result"]
    scene.render.image_settings.file_format = "WEBP"
    scene.render.image_settings.quality = 90
    img.save_render(os.path.join(out_dir, f"{idx}.webp"), scene=scene)
    if preview:
        scene.render.image_settings.file_format = "PNG"
        img.save_render(preview, scene=scene)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    only, out_dir, samples, scale, preview = None, "frontend/src/assets/books", 64, 2, None
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--only":
            only = int(argv[i + 1]); i += 2
        elif a == "--out":
            out_dir = argv[i + 1]; i += 2
        elif a == "--samples":
            samples = int(argv[i + 1]); i += 2
        elif a == "--scale":
            scale = int(argv[i + 1]); i += 2
        elif a == "--preview":
            preview = argv[i + 1]; i += 2
        else:
            i += 1
    tmp = tempfile.mkdtemp(prefix="kafedra-books-")
    for idx, b in enumerate(BOOKS):
        if only is not None and idx != only:
            continue
        bpy.ops.wm.read_factory_settings(use_empty=True)
        build_book(b, idx, out_dir, tmp)
        render(idx, out_dir, samples, scale, preview)
        print(f"BOOK {idx} OK -> {out_dir}/{idx}.webp")


main()
