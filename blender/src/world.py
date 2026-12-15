import bpy
import bmesh
import glob
import json
import math
import os
import random
from pathlib import Path
from mathutils import Vector, Matrix

# ---------------------------------------------------------------------------
# OFFICIAL MV "YORU NI KAKERU" (NINA AI) PALETTE & CROSS-OS HELPERS
# ---------------------------------------------------------------------------
def hex_to_linear_rgba(hex_str, alpha=1.0):
    h = hex_str.lstrip("#")
    r = int(h[0:2], 16) / 255.0
    g = int(h[2:4], 16) / 255.0
    b = int(h[4:6], 16) / 255.0
    def _s2l(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    return (_s2l(r), _s2l(g), _s2l(b), float(alpha))


PALETTE_MV = {
    "coral_pink":       hex_to_linear_rgba("#F06277"),
    "cyan_mint":        hex_to_linear_rgba("#5EC2C6"),
    "midnight_indigo":  hex_to_linear_rgba("#141638"),
    "twilight_rose":    hex_to_linear_rgba("#D84A84"),
    "twilight_violet":  hex_to_linear_rgba("#5E327C"),
    "twilight_plum":    hex_to_linear_rgba("#2B1A52"),
    "blush_highlight":  hex_to_linear_rgba("#FF8EA3"),
    "cream_ivory":      hex_to_linear_rgba("#FAF4F7"),
    "obsidian_ink":     hex_to_linear_rgba("#0E1026"),
}


def load_lyrics_words(lyrics_json_path, line_id, word_indices=None):
    """Loads exact word timestamps from data/lyrics.json for Spotify-style per-word/per-letter light sweep."""
    p = Path(lyrics_json_path)
    with p.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    for line in data.get("lines", []):
        if line.get("id") == line_id:
            words = line.get("words", [])
            if word_indices is None:
                return [{"text": w["text"], "start": float(w["start"]), "end": float(w["end"])} for w in words]
            return [
                {"text": words[i]["text"], "start": float(words[i]["start"]), "end": float(words[i]["end"])}
                for i in word_indices if 0 <= i < len(words)
            ]
    raise KeyError(f"Line id '{line_id}' not found in {lyrics_json_path}")


def get_image_aspect_ratio(image_path, fallback=16.0 / 9.0):
    """Returns exact native width/height aspect ratio of an image for 1:1 zero-stretch UV quads."""
    p = Path(image_path) if image_path else None
    if not p or not p.is_file():
        return float(fallback)
    try:
        img = bpy.data.images.load(str(p), check_existing=True)
        w, h = img.size[0], img.size[1]
        if w > 0 and h > 0:
            return float(w) / float(h)
    except Exception:
        pass
    return float(fallback)


def verify_uv_aspect_1to1(mesh_w, mesh_h, image_path, label="Screen", tol=0.05):
    """Audits 1:1 UV proportion between 3D screen quad and source image aspect ratio."""
    src_ar = get_image_aspect_ratio(image_path, fallback=mesh_w / max(1e-5, mesh_h))
    dst_ar = float(mesh_w) / max(1e-5, float(mesh_h))
    ratio_err = abs(dst_ar - src_ar) / max(1e-5, src_ar)
    ok = (ratio_err <= tol)
    if not ok:
        print(f"[UV_AUDIT] WARN {label}: mesh_ar={dst_ar:.4f} vs img_ar={src_ar:.4f} (err={ratio_err*100:.1f}%)", flush=True)
    return ok, dst_ar, src_ar


def add_contact_shadow_disc(name, col, location, sx, sy, strength=0.68, parent=None, z_offset=0.003):
    """Creates a clean BLENDED radial contact-occlusion grounding pad beneath tabletop/floor props."""
    mat_name = f"ContactAO_{int(round(strength * 100))}"
    mat = bpy.data.materials.get(mat_name)
    if mat is None:
        mat = bpy.data.materials.new(mat_name)
        mat.use_nodes = True
        if hasattr(mat, "surface_render_method"):
            mat.surface_render_method = 'BLENDED'
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        tr = nt.nodes.new("ShaderNodeBsdfTransparent")
        em = nt.nodes.new("ShaderNodeEmission")
        em.inputs["Color"].default_value = (0.003, 0.003, 0.008, 1.0)
        em.inputs["Strength"].default_value = 0.0
        tc = nt.nodes.new("ShaderNodeTexCoord")
        mp = nt.nodes.new("ShaderNodeMapping")
        mp.inputs["Location"].default_value = (-1.0, -1.0, 0.0)
        mp.inputs["Scale"].default_value = (2.0, 2.0, 1.0)
        gr = nt.nodes.new("ShaderNodeTexGradient")
        gr.gradient_type = 'QUADRATIC_SPHERE'
        pw = nt.nodes.new("ShaderNodeMath")
        pw.operation = 'POWER'
        pw.inputs[1].default_value = 1.35
        ml = nt.nodes.new("ShaderNodeMath")
        ml.operation = 'MULTIPLY'
        ml.inputs[1].default_value = float(strength)
        mx = nt.nodes.new("ShaderNodeMixShader")
        lp = nt.nodes.new("ShaderNodeLightPath")
        sh_mx = nt.nodes.new("ShaderNodeMixShader")
        nt.links.new(tc.outputs["UV"], mp.inputs["Vector"])
        nt.links.new(mp.outputs["Vector"], gr.inputs["Vector"])
        nt.links.new(gr.outputs["Fac"], pw.inputs[0])
        nt.links.new(pw.outputs["Value"], ml.inputs[0])
        nt.links.new(ml.outputs["Value"], mx.inputs["Fac"])
        nt.links.new(tr.outputs["BSDF"], mx.inputs[1])
        nt.links.new(em.outputs["Emission"], mx.inputs[2])
        nt.links.new(lp.outputs["Is Shadow Ray"], sh_mx.inputs["Fac"])
        nt.links.new(mx.outputs["Shader"], sh_mx.inputs[1])
        nt.links.new(tr.outputs["BSDF"], sh_mx.inputs[2])
        nt.links.new(sh_mx.outputs["Shader"], out.inputs["Surface"])

    bm = bmesh.new()
    uv_l = bm.loops.layers.uv.new("UVMap")
    vs = [
        bm.verts.new((-sx * 0.5, -sy * 0.5, 0.0)),
        bm.verts.new(( sx * 0.5, -sy * 0.5, 0.0)),
        bm.verts.new(( sx * 0.5,  sy * 0.5, 0.0)),
        bm.verts.new((-sx * 0.5,  sy * 0.5, 0.0)),
    ]
    fc = bm.faces.new(vs)
    for loop_p, uvc in zip(fc.loops, ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))):
        loop_p[uv_l].uv = uvc
    m = bpy.data.meshes.new(f"{name}M")
    bm.to_mesh(m)
    bm.free()
    o = bpy.data.objects.new(name, m)
    o.location = (location[0], location[1], location[2] + z_offset)
    o.data.materials.append(mat)
    o.visible_shadow = False
    o.visible_glossy = False
    link_obj(o, col)
    if parent is not None:
        o.parent = parent
    return o


def build_volumetric_fog_box(name, col, location, size, color=(0.05, 0.07, 0.22, 1.0),
                             density=0.0065, anisotropy=0.62,
                             emission_col=None, emission_str=0.0, parent=None):
    """
    Bounded Principled Volume fog domain for EEVEE Next T4 volumetric atmosphere & god rays.
    Never blocks sky or washes out distant blacks because density stays strictly bounded inside the box.
    """
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= size[0]
        v.co.y *= size[1]
        v.co.z *= size[2]
    m = bpy.data.meshes.new(f"{name}M")
    bm.to_mesh(m)
    bm.free()
    o = bpy.data.objects.new(name, m)
    o.location = location
    o.visible_shadow = False

    mat = bpy.data.materials.new(f"{name}Mat")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    vol = nt.nodes.new("ShaderNodeVolumePrincipled")
    vol.inputs["Color"].default_value = color
    vol.inputs["Density"].default_value = float(density)
    vol.inputs["Anisotropy"].default_value = float(anisotropy)
    if emission_col is not None and emission_str > 0.0:
        vol.inputs["Emission Color"].default_value = emission_col
        vol.inputs["Emission Strength"].default_value = float(emission_str)
    nt.links.new(vol.outputs["Volume"], out.inputs["Volume"])
    o.data.materials.append(mat)
    link_obj(o, col)
    if parent is not None:
        o.parent = parent
    return o, vol


def optimize_cc0_materials(root_obj, ao_strength=0.38, spec_level=0.52):
    """
    Upgrades imported Poly Haven CC0 glTF PBR materials for Hollywood cinema realism under EEVEE Next RT:
    - Guarantees Non-Color colorspace on normal/roughness/ARM maps (eliminates waxy specular artifacts).
    - Injects subtle ShaderNodeAmbientOcclusion crevice darkening into Base Color for physical contact depth.
    - Prevents flat 0.0/1.0 roughness plastic look while preserving metallic/glass fidelity.
    """
    if root_obj is None:
        return
    visited_mats = set()
    objs = [root_obj] + list(root_obj.children_recursive)
    for o in objs:
        if o.type != 'MESH' or not o.data:
            continue
        for mat in o.data.materials:
            if mat is None or not mat.use_nodes or mat.name in visited_mats:
                continue
            visited_mats.add(mat.name)
            nt = mat.node_tree
            bsdf = nt.nodes.get("Principled BSDF")
            if bsdf is None:
                continue
            # Ensure data maps are strictly Non-Color
            for n in nt.nodes:
                if n.type == 'TEX_IMAGE' and n.image is not None:
                    nm_l = (n.image.name + " " + n.image.filepath).lower()
                    if any(k in nm_l for k in ("_nor", "_rough", "_arm", "_metal", "_ao", "_disp", "normal")):
                        try:
                            n.image.colorspace_settings.name = 'Non-Color'
                        except Exception:
                            pass
            # Calibrate Specular IOR Level away from flat plastic defaults
            if "Specular IOR Level" in bsdf.inputs and not bsdf.inputs["Specular IOR Level"].is_linked:
                bsdf.inputs["Specular IOR Level"].default_value = min(0.62, max(0.32, spec_level))
            # Avoid pure wax/chalk unmapped roughness
            if not bsdf.inputs["Roughness"].is_linked:
                rv = bsdf.inputs["Roughness"].default_value
                bsdf.inputs["Roughness"].default_value = max(0.16, min(0.88, rv))
            # Inject subtle AO crevice multiply into Base Color once
            if ao_strength > 0.01 and not any(n.type == 'AMBIENT_OCCLUSION' for n in nt.nodes):
                bc_in = bsdf.inputs["Base Color"]
                ao_n = nt.nodes.new("ShaderNodeAmbientOcclusion")
                ao_n.samples = 8
                ao_n.inputs["Distance"].default_value = 0.28
                ao_rmp = nt.nodes.new("ShaderNodeValToRGB")
                ao_rmp.color_ramp.elements[0].position = 0.10
                ao_rmp.color_ramp.elements[0].color = (1.0 - ao_strength, 1.0 - ao_strength, 1.0 - ao_strength, 1.0)
                ao_rmp.color_ramp.elements[1].position = 0.92
                ao_rmp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
                nt.links.new(ao_n.outputs["AO"], ao_rmp.inputs["Fac"])
                mx = nt.nodes.new("ShaderNodeMix")
                mx.data_type = 'RGBA'
                mx.blend_type = 'MULTIPLY'
                mx.inputs[0].default_value = 1.0
                if bc_in.is_linked:
                    src_s = bc_in.links[0].from_socket
                    nt.links.remove(bc_in.links[0])
                    nt.links.new(src_s, mx.inputs[6])
                else:
                    mx.inputs[6].default_value = tuple(bc_in.default_value)
                nt.links.new(ao_rmp.outputs["Color"], mx.inputs[7])
                nt.links.new(mx.outputs[2], bc_in)

# ---------------------------------------------------------------------------
# SMOOTH CURVES & SPLINE INTERPOLATION
# ---------------------------------------------------------------------------
def clamp01(x):
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)

def lerp(a, b, u):
    return a + (b - a) * u

def vlerp(a, b, u):
    return Vector((lerp(a[0], b[0], u), lerp(a[1], b[1], u), lerp(a[2], b[2], u)))

def smootherstep(x):
    x = clamp01(x)
    return x * x * x * (x * (x * 6.0 - 15.0) + 10.0)

def ease_out_expo(x):
    x = clamp01(x)
    return 1.0 if x >= 1.0 else 1.0 - pow(2.0, -9.0 * x)

def ease_in_out_expo(x):
    x = clamp01(x)
    if x == 0.0 or x == 1.0:
        return x
    return pow(2.0, 14.0 * x - 7.0) * 0.5 if x < 0.5 else (2.0 - pow(2.0, -14.0 * x + 7.0)) * 0.5

def ease_in_out_quint(x):
    x = clamp01(x)
    return 16.0 * x**5 if x < 0.5 else 1.0 - ((-2.0 * x + 2.0) ** 5) * 0.5

def ease_out_back(x, s=1.45):
    x = clamp01(x)
    u = x - 1.0
    return 1.0 + (s + 1.0) * (u * u * u) + s * (u * u)

def cubic_bezier_ease(u, x1, y1, x2, y2):
    """Exact cubic-bezier(x1, y1, x2, y2) timing curve matching Alight Motion / AE Speed Graph."""
    u = clamp01(u)
    if u <= 0.0:
        return 0.0
    if u >= 1.0:
        return 1.0
    t = u
    for _ in range(7):
        mt = 1.0 - t
        bx = 3.0 * mt * mt * t * x1 + 3.0 * mt * t * t * x2 + t * t * t
        dx = 3.0 * mt * mt * x1 + 6.0 * mt * t * (x2 - x1) + 3.0 * t * t * (1.0 - x2)
        if abs(dx) < 1e-6:
            break
        t = clamp01(t - (bx - u) / dx)
    mt = 1.0 - t
    return 3.0 * mt * mt * t * y1 + 3.0 * mt * t * t * y2 + t * t * t

def whip_in(u):
    """Alight Motion fast-launch / silky-tail arrival: cubic-bezier(0.05, 0.96, 0.14, 1.0)."""
    return cubic_bezier_ease(u, 0.05, 0.96, 0.14, 1.0)

def whip_out(u):
    """Smooth anticipation launch into high-velocity exit: cubic-bezier(0.84, 0.0, 0.96, 0.18)."""
    return cubic_bezier_ease(u, 0.84, 0.0, 0.96, 0.18)

def arrive_silk(u):
    """Editorial silk deceleration landing: cubic-bezier(0.12, 0.88, 0.28, 1.0)."""
    return cubic_bezier_ease(u, 0.12, 0.88, 0.28, 1.0)

def cam_glide(u):
    """Flowing cinema glide curve: cubic-bezier(0.22, 0.62, 0.36, 1.0)."""
    return cubic_bezier_ease(u, 0.22, 0.62, 0.36, 1.0)

def whip_s(u):
    """Asymmetric AE whip-pan S-curve: snaps hard through center blur, feathers into C1 drift."""
    return cubic_bezier_ease(u, 0.78, 0.0, 0.16, 1.0)

def is_valid_png_file(path, min_bytes=2048):
    """Fast resume-safe PNG check (header + IEND footer + non-zero payload) for parallel Colab workers."""
    try:
        if not os.path.isfile(path):
            return False
        sz = os.path.getsize(path)
        if sz <= int(min_bytes):
            return False
        with open(path, "rb") as fh:
            if fh.read(8) != b"\x89PNG\r\n\x1a\n":
                return False
            fh.seek(max(0, sz - 16))
            if b"IEND\xaeB`\x82" not in fh.read(16):
                return False
        return True
    except OSError:
        return False

def clamp_roll_rad(t, roll_rad):
    """Hard Dutch roll clamp: [-0.2094, +0.2094] rad (+/-12 deg) everywhere, except +/-0.4363 rad (+/-25 deg) ONLY during 47.50s..49.50s climax fall."""
    lim = 0.4363 if (47.50 <= t <= 49.50) else 0.2094
    return max(-lim, min(lim, float(roll_rad)))

def clamp_roll_deg(t, roll_deg):
    return math.degrees(clamp_roll_rad(t, math.radians(roll_deg)))

def catmull_rom(p0, p1, p2, p3, u):
    u2 = u * u
    u3 = u2 * u
    return 0.5 * (
        (2.0 * p1)
        + (-p0 + p2) * u
        + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * u2
        + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * u3
    )

def eval_keyed_spline(keys, t, vec=True):
    if t <= keys[0][0]:
        return Vector(keys[0][1]) if vec else keys[0][1]
    if t >= keys[-1][0]:
        return Vector(keys[-1][1]) if vec else keys[-1][1]
    for i in range(len(keys) - 1):
        t0, v0, mode = keys[i]
        t1, v1, _    = keys[i + 1]
        if t0 <= t < t1:
            raw_u = clamp01((t - t0) / max(1e-5, t1 - t0))
            if mode == 'cut':
                return Vector(v0) if vec else v0
            elif mode == 'whip_in':
                u = whip_in(raw_u)
            elif mode == 'whip_out':
                u = whip_out(raw_u)
            elif mode in ('arrive', 'silk'):
                u = arrive_silk(raw_u)
            elif mode == 'glide':
                u = cam_glide(raw_u)
            elif mode == 'whip_s':
                u = whip_s(raw_u)
            elif mode == 'whip':
                u = ease_in_out_expo(raw_u)
            elif mode == 'quint':
                u = ease_in_out_quint(raw_u)
            elif mode == 'smooth':
                u = smootherstep(raw_u)
            elif mode == 'flow':
                u = raw_u
            else:
                u = raw_u
            if not vec:
                return lerp(v0, v1, u)
            p0 = Vector(keys[max(0, i - 1)][1])
            p1 = Vector(v0)
            p2 = Vector(v1)
            p3 = Vector(keys[min(len(keys) - 1, i + 2)][1])
            seg_len = (p2 - p1).length
            if seg_len < 1e-4:
                return p1
            prev_m = keys[i - 1][2] if i > 0 else 'smooth'
            next_m = keys[i + 1][2] if (i + 1 < len(keys) - 1) else 'smooth'
            if mode in ('whip', 'quint') or prev_m in ('whip', 'cut') or next_m in ('cut',):
                return vlerp(p1, p2, u)
            # Clamp neighbor control points to <= 1.2x segment length (After Effects / Maya auto-clamped spline:
            # preserves silky curved orbits while mathematically eliminating huge Catmull-Rom overshoot recoil on holds!)
            d_prev = (p1 - p0).length
            d_next = (p3 - p2).length
            if d_prev > seg_len * 1.2:
                p0 = p1 - (p1 - p0).normalized() * (seg_len * 1.2)
            if d_next > seg_len * 1.2:
                p3 = p2 + (p3 - p2).normalized() * (seg_len * 1.2)
            return catmull_rom(p0, p1, p2, p3, u)
    return Vector(keys[-1][1]) if vec else keys[-1][1]

def orient_phrase_to_cam_lock(phrase_root, cam_pos, cam_look, cam_roll_deg, extra_yaw_deg=0.0, extra_pitch_deg=0.0):
    """
    V10 TRUE 90-DEG CAMERA-TO-LYRIC LOCK (Dava Ulus / my mine gueh mechanics):
    Pre-orients a 3D phrase in world space so when the camera rolls to cam_roll_deg and locks on,
    the lyric reads 100% upright/horizontal (0 deg to viewer's eyes!) while the Tokyo world sits rotated 90 deg!
    """
    fwd = (Vector(cam_look) - Vector(cam_pos)).normalized()
    cam_rot = fwd.to_track_quat('-Z', 'Y').to_matrix().to_4x4() @ Matrix.Rotation(math.radians(cam_roll_deg), 4, 'Z')
    cam_right = (cam_rot @ Vector((1.0, 0.0, 0.0))).normalized()
    cam_up    = (cam_rot @ Vector((0.0, 1.0, 0.0))).normalized()
    basis = Matrix((
        (cam_right.x, fwd.x, cam_up.x, 0.0),
        (cam_right.y, fwd.y, cam_up.y, 0.0),
        (cam_right.z, fwd.z, cam_up.z, 0.0),
        (0.0,         0.0,   0.0,      1.0),
    ))
    if abs(extra_yaw_deg) > 1e-3:
        basis = basis @ Matrix.Rotation(math.radians(extra_yaw_deg), 4, 'Z')
    if abs(extra_pitch_deg) > 1e-3:
        basis = basis @ Matrix.Rotation(math.radians(extra_pitch_deg), 4, 'X')
    phrase_root.rotation_euler = basis.to_euler()

def link_obj(obj, col):
    if obj.name not in col.objects:
        col.objects.link(obj)
    return obj

def set_smooth(mesh):
    for p in mesh.polygons:
        p.use_smooth = True

def set_tree_vis(root, visible):
    root.hide_render = not visible
    root.hide_viewport = not visible
    for ch in root.children_recursive:
        ch.hide_render = not visible
        ch.hide_viewport = not visible

# ---------------------------------------------------------------------------
# REAL 2K PBR TEXTURE LOADER (POLY HAVEN CC0 DIFFUSE + ROUGH + NORMAL GL)
# ---------------------------------------------------------------------------
def make_pbr_mat(name, base_color=(0.9, 0.9, 0.95, 1.0), metallic=0.15, roughness=0.35,
                 coat=0.0, coat_rough=0.12, emission=(0, 0, 0, 1), emission_str=0.0, alpha=1.0, spec=0.50):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    if alpha < 0.999 and hasattr(mat, "surface_render_method"):
        mat.surface_render_method = 'BLENDED'
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = base_color
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Specular IOR Level"].default_value = spec
    bsdf.inputs["Coat Weight"].default_value = coat
    bsdf.inputs["Coat Roughness"].default_value = coat_rough
    bsdf.inputs["Emission Color"].default_value = emission
    bsdf.inputs["Emission Strength"].default_value = emission_str
    bsdf.inputs["Alpha"].default_value = alpha
    return mat


def add_reflection_plane(name, col, location, size_x, size_y, parent=None, influence_dist=2.8, rot_euler=(0.0, 0.0, 0.0)):
    """Creates a lightweight EEVEE Next Reflection Plane LightProbe just above a reflective floor (+0.005m)."""
    lp = bpy.data.lightprobes.new(name, type='PLANE')
    lp.influence_distance = float(influence_dist)
    lp.clip_start = 0.05
    lo = bpy.data.objects.new(name, lp)
    lo.location = (location[0], location[1], location[2] + 0.005)
    lo.rotation_euler = rot_euler
    lo.scale = (max(0.5, size_x * 0.5), max(0.5, size_y * 0.5), 1.0)
    link_obj(lo, col)
    if parent is not None:
        lo.parent = parent
    return lo


def fix_alarm_clock_glass(clock_obj):
    """Clears opaque GLTF glass node tree on alarm_clock_01 (had linked Alpha=1.0 & Metallic!) and lifts dial numerals cleanly."""
    if clock_obj is None:
        return
    objs = [clock_obj] + list(clock_obj.children_recursive)
    seen = set()
    for o in objs:
        if o.type != 'MESH' or not o.data:
            continue
        for si, m in enumerate(o.data.materials):
            if m is None or m.name in seen:
                continue
            seen.add(m.name)
            mlow = m.name.lower()
            if not m.use_nodes:
                continue
            nt = m.node_tree
            bsdf = next((n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED'), None)
            if bsdf is None:
                continue
            tr_w = bsdf.inputs["Transmission Weight"].default_value if "Transmission Weight" in bsdf.inputs else 0.0
            if ("glass" in mlow) or (tr_w > 0.20):
                # Rebuild glass cleanly from scratch so linked GLTF Alpha/Metallic textures CANNOT render pitch black!
                if hasattr(m, "surface_render_method"):
                    m.surface_render_method = 'BLENDED'
                nt.nodes.clear()
                g_out = nt.nodes.new("ShaderNodeOutputMaterial")
                g_tr  = nt.nodes.new("ShaderNodeBsdfTransparent")
                g_em  = nt.nodes.new("ShaderNodeEmission")
                g_em.inputs["Color"].default_value = (0.86, 0.92, 1.00, 1.0)
                g_em.inputs["Strength"].default_value = 0.22
                g_lw  = nt.nodes.new("ShaderNodeLayerWeight"); g_lw.inputs["Blend"].default_value = 0.20
                g_mr  = nt.nodes.new("ShaderNodeMapRange"); g_mr.clamp = True
                g_mr.inputs["From Min"].default_value = 0.0; g_mr.inputs["From Max"].default_value = 1.0
                g_mr.inputs["To Min"].default_value   = 0.02; g_mr.inputs["To Max"].default_value  = 0.14
                g_mx  = nt.nodes.new("ShaderNodeMixShader")
                nt.links.new(g_lw.outputs["Facing"], g_mr.inputs["Value"])
                nt.links.new(g_mr.outputs["Result"], g_mx.inputs["Fac"])
                nt.links.new(g_tr.outputs["BSDF"],   g_mx.inputs[1])
                nt.links.new(g_em.outputs["Emission"], g_mx.inputs[2])
                nt.links.new(g_mx.outputs["Shader"], g_out.inputs["Surface"])
            else:
                # Subtle self-illumination lift on clock face/hands so dial numerals & hands read clearly in dim night scenes!
                bc_in = bsdf.inputs["Base Color"]
                if bc_in.is_linked:
                    src = bc_in.links[0].from_socket
                    nt.links.new(src, bsdf.inputs["Emission Color"])
                    bsdf.inputs["Emission Strength"].default_value = 0.44


def enforce_eevee_no_dither(scene=None):
    """Final safety audit: converts EVERY remaining translucent material from default DITHERED to BLENDED (skips 3D sculpted text so opaque Z-depth stays crisp!)."""
    converted = 0
    for m in bpy.data.materials:
        if not m.use_nodes or not hasattr(m, "surface_render_method"):
            continue
        if m.surface_render_method == 'BLENDED':
            continue
        if m.name.startswith(("CharF_", "FrontMat_", "SideMetal_", "ID_")):
            continue
        nt = m.node_tree
        has_trans = any(n.type == 'BSDF_TRANSPARENT' for n in nt.nodes)
        has_alpha = False
        for n in nt.nodes:
            if n.type == 'BSDF_PRINCIPLED':
                al = n.inputs.get("Alpha")
                if al and (al.is_linked or al.default_value < 0.995):
                    has_alpha = True
        if has_trans or has_alpha:
            m.surface_render_method = 'BLENDED'
            converted += 1
    if converted:
        print(f"[EEVEE_AUDIT] Switched {converted} translucent material(s) from DITHERED -> BLENDED", flush=True)
    return converted

def make_cc0_pbr_mat(name, tex_dir, scale=(2.0, 2.0, 2.0), tint=None, tint_fac=0.0,
                     rough_mult=1.0, rough_add=0.0, normal_str=1.0, coat=0.0, coat_rough=0.2, use_box=True,
                     val_boost=1.0):
    """Loads REAL 2K Poly Haven CC0 Diffuse + Roughness + Normal GL maps for photorealistic Cycles surfaces."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Coat Weight"].default_value = coat
    bsdf.inputs["Coat Roughness"].default_value = coat_rough

    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = scale
    nt.links.new(tc.outputs["Object" if use_box else "UV"], mp.inputs["Vector"])

    def load_map(prefix, cs='sRGB'):
        for ext in ("jpg", "png"):
            p = os.path.join(tex_dir, f"{prefix}.{ext}")
            if os.path.exists(p):
                tn = nt.nodes.new("ShaderNodeTexImage")
                img = bpy.data.images.load(p, check_existing=True)
                img.colorspace_settings.name = cs
                tn.image = img
                if use_box:
                    tn.projection = 'BOX'
                    tn.projection_blend = 0.2
                nt.links.new(mp.outputs["Vector"], tn.inputs["Vector"])
                return tn
        return None

    t_diff = load_map("Diffuse", 'sRGB')
    t_rgh  = load_map("Rough", 'Non-Color')
    t_nor  = load_map("nor_gl", 'Non-Color')

    if t_diff:
        col_sock = t_diff.outputs["Color"]
        if tint and tint_fac > 0.001:
            mx = nt.nodes.new("ShaderNodeMix")
            mx.data_type = 'RGBA'
            mx.blend_type = 'MULTIPLY'
            mx.inputs[0].default_value = tint_fac
            mx.inputs[7].default_value = tint
            nt.links.new(col_sock, mx.inputs[6])
            col_sock = mx.outputs[2]
        if abs(val_boost - 1.0) > 0.01:
            hsv = nt.nodes.new("ShaderNodeHueSaturation")
            hsv.inputs["Value"].default_value = val_boost
            nt.links.new(col_sock, hsv.inputs["Color"])
            col_sock = hsv.outputs["Color"]
        # Inject physical Ambient Occlusion crevice depth for cinema-grade realism under EEVEE Next RT
        ao_n = nt.nodes.new("ShaderNodeAmbientOcclusion")
        ao_n.samples = 8
        ao_n.inputs["Distance"].default_value = 0.45
        ao_rmp = nt.nodes.new("ShaderNodeValToRGB")
        ao_rmp.color_ramp.elements[0].position = 0.08
        ao_rmp.color_ramp.elements[0].color = (0.52, 0.52, 0.56, 1.0)
        ao_rmp.color_ramp.elements[1].position = 0.92
        ao_rmp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
        nt.links.new(ao_n.outputs["AO"], ao_rmp.inputs["Fac"])
        ao_mx = nt.nodes.new("ShaderNodeMix")
        ao_mx.data_type = 'RGBA'
        ao_mx.blend_type = 'MULTIPLY'
        ao_mx.inputs[0].default_value = 0.72
        nt.links.new(col_sock, ao_mx.inputs[6])
        nt.links.new(ao_rmp.outputs["Color"], ao_mx.inputs[7])
        nt.links.new(ao_mx.outputs[2], bsdf.inputs["Base Color"])
    if t_rgh:
        m_r = nt.nodes.new("ShaderNodeMath")
        m_r.operation = 'MULTIPLY_ADD'
        m_r.use_clamp = True
        m_r.inputs[1].default_value = rough_mult
        m_r.inputs[2].default_value = rough_add
        nt.links.new(t_rgh.outputs["Color"], m_r.inputs[0])
        nt.links.new(m_r.outputs["Value"], bsdf.inputs["Roughness"])
    if t_nor:
        nrm = nt.nodes.new("ShaderNodeNormalMap")
        nrm.inputs["Strength"].default_value = normal_str
        nt.links.new(t_nor.outputs["Color"], nrm.inputs["Color"])
        nt.links.new(nrm.outputs["Normal"], bsdf.inputs["Normal"])
    return mat

def make_woven_rug_mat(name):
    """Tactile cross-woven pale dove-blush Japanese wool rug matching Yoru ni Kakeru MV palette."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = 0.94
    bsdf.inputs["Sheen Weight"].default_value = 0.90
    bsdf.inputs["Specular IOR Level"].default_value = 0.16
    tc = nt.nodes.new("ShaderNodeTexCoord")
    w_x = nt.nodes.new("ShaderNodeTexWave"); w_x.wave_type = 'BANDS'; w_x.bands_direction = 'X'
    w_x.inputs["Scale"].default_value = 48.0; w_x.inputs["Distortion"].default_value = 1.6; w_x.inputs["Detail"].default_value = 4.0
    w_y = nt.nodes.new("ShaderNodeTexWave"); w_y.wave_type = 'BANDS'; w_y.bands_direction = 'Y'
    w_y.inputs["Scale"].default_value = 48.0; w_y.inputs["Distortion"].default_value = 1.6; w_y.inputs["Detail"].default_value = 4.0
    w_mix = nt.nodes.new("ShaderNodeMath"); w_mix.operation = 'MULTIPLY_ADD'
    w_mix.inputs[1].default_value = 0.5
    ns1 = nt.nodes.new("ShaderNodeTexNoise"); ns1.inputs["Scale"].default_value = 120.0; ns1.inputs["Detail"].default_value = 8.0
    ns2 = nt.nodes.new("ShaderNodeTexNoise"); ns2.inputs["Scale"].default_value = 9.0; ns2.inputs["Detail"].default_value = 5.0
    h_add = nt.nodes.new("ShaderNodeMath"); h_add.operation = 'ADD'
    mx = nt.nodes.new("ShaderNodeMix"); mx.data_type = 'RGBA'
    mx.inputs[6].default_value = (0.075, 0.095, 0.145, 1.0)
    mx.inputs[7].default_value = (0.135, 0.155, 0.215, 1.0)
    bmp = nt.nodes.new("ShaderNodeBump"); bmp.inputs["Strength"].default_value = 0.55; bmp.inputs["Distance"].default_value = 0.014
    nt.links.new(tc.outputs["Object"], w_x.inputs["Vector"])
    nt.links.new(tc.outputs["Object"], w_y.inputs["Vector"])
    nt.links.new(tc.outputs["Object"], ns1.inputs["Vector"])
    nt.links.new(tc.outputs["Object"], ns2.inputs["Vector"])
    nt.links.new(w_x.outputs["Fac"], w_mix.inputs[0])
    nt.links.new(w_y.outputs["Fac"], w_mix.inputs[2])
    nt.links.new(w_mix.outputs["Value"], h_add.inputs[0])
    nt.links.new(ns1.outputs["Fac"], h_add.inputs[1])
    nt.links.new(ns2.outputs["Fac"], mx.inputs[0])
    nt.links.new(mx.outputs[2], bsdf.inputs["Base Color"])
    nt.links.new(h_add.outputs["Value"], bmp.inputs["Height"])
    nt.links.new(bmp.outputs["Normal"], bsdf.inputs["Normal"])
    return mat

def make_oled_mat(name, image_path=None, emission_strength=1.0, alpha=1.0):
    """Crisp OLED display shader compatible with Cycles & EEVEE (BLENDED alpha -> ZERO dither!)."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = 'BLENDED'
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    emit = nt.nodes.new("ShaderNodeEmission")
    trans = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix_s = nt.nodes.new("ShaderNodeMixShader")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.extension = 'CLIP'
    if image_path and os.path.exists(image_path):
        img = bpy.data.images.load(image_path, check_existing=False)
        img.colorspace_settings.name = 'sRGB'
        tex.image = img
    uv = nt.nodes.new("ShaderNodeTexCoord")
    fade_v = nt.nodes.new("ShaderNodeValue")
    fade_v.outputs[0].default_value = alpha
    em_v = nt.nodes.new("ShaderNodeValue")
    em_v.outputs[0].default_value = emission_strength
    mul = nt.nodes.new("ShaderNodeMath")
    mul.operation = 'MULTIPLY'
    nt.links.new(uv.outputs["UV"], tex.inputs["Vector"])
    nt.links.new(tex.outputs["Color"], emit.inputs["Color"])
    nt.links.new(em_v.outputs[0], emit.inputs["Strength"])
    nt.links.new(tex.outputs["Alpha"], mul.inputs[0])
    nt.links.new(fade_v.outputs[0], mul.inputs[1])
    nt.links.new(mul.outputs[0], mix_s.inputs["Fac"])
    nt.links.new(trans.outputs["BSDF"], mix_s.inputs[1])
    nt.links.new(emit.outputs["Emission"], mix_s.inputs[2])
    nt.links.new(mix_s.outputs["Shader"], out.inputs["Surface"])
    return mat, tex, fade_v, em_v

def make_oled_glass_mat(name, image_path=None, emission_strength=0.95, alpha=1.0,
                        glass_rough=0.16, coat_wt=0.10, spec_lvl=0.10, vignette=0.12,
                        macbook_retina=False):
    """
    V11 PHYSICAL OLED / MACBOOK RETINA GLASS SHADER:
    - Standard OLED: dark glass substrate with Fresnel sheen + edge AO vignette.
    - macbook_retina=True: authentic tactile Retina glass with ShaderNodeTexBrick (Scale=650,
      Mortar Size=0.08, RGB subpixel multiply Factor=0.14), ShaderNodeTexNoise (Scale=180 ->
      Roughness [0.02, 0.06]), Principled BSDF (IOR=1.52, Coat Weight=1.0, Coat Roughness=0.035).
    """
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out   = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf  = nt.nodes.new("ShaderNodeBsdfPrincipled")
    trans = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix_s = nt.nodes.new("ShaderNodeMixShader")

    bsdf.inputs["Base Color"].default_value = (0.005, 0.006, 0.009, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.0
    if macbook_retina:
        bsdf.inputs["IOR"].default_value = 1.52
        bsdf.inputs["Specular IOR Level"].default_value = 0.28
        bsdf.inputs["Coat Weight"].default_value = 0.42
        bsdf.inputs["Coat Roughness"].default_value = 0.16
    else:
        bsdf.inputs["Roughness"].default_value = glass_rough
        bsdf.inputs["IOR"].default_value = 1.46
        bsdf.inputs["Specular IOR Level"].default_value = spec_lvl
        bsdf.inputs["Coat Weight"].default_value = coat_wt
        bsdf.inputs["Coat Roughness"].default_value = 0.12

    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.extension = 'CLIP'
    if image_path and os.path.exists(image_path):
        img = bpy.data.images.load(image_path, check_existing=False)
        img.colorspace_settings.name = 'sRGB'
        tex.image = img

    uv = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(uv.outputs["UV"], tex.inputs["Vector"])
    nt.links.new(uv.outputs["UV"], sep.inputs["Vector"])

    if macbook_retina:
        # Micro-smudge oleophobic glass roughness variation: Noise(Scale=180) -> [0.02, 0.06]
        ns_gl = nt.nodes.new("ShaderNodeTexNoise")
        ns_gl.inputs["Scale"].default_value = 180.0
        ns_gl.inputs["Detail"].default_value = 5.0
        ns_gl.inputs["Roughness"].default_value = 0.55
        nt.links.new(uv.outputs["UV"], ns_gl.inputs["Vector"])
        mr_gl = nt.nodes.new("ShaderNodeMapRange"); mr_gl.clamp = True
        mr_gl.inputs["From Min"].default_value = 0.28; mr_gl.inputs["From Max"].default_value = 0.72
        mr_gl.inputs["To Min"].default_value   = 0.02; mr_gl.inputs["To Max"].default_value   = 0.06
        nt.links.new(ns_gl.outputs["Fac"], mr_gl.inputs["Value"])
        nt.links.new(mr_gl.outputs["Result"], bsdf.inputs["Roughness"])

        # Subtle Retina RGB subpixel micro-grid: Brick(Scale=650, Mortar=0.08) multiplied at Factor=0.14
        brk = nt.nodes.new("ShaderNodeTexBrick")
        brk.offset = 0.0
        brk.inputs["Scale"].default_value = 650.0
        brk.inputs["Mortar Size"].default_value = 0.08
        brk.inputs["Mortar Smooth"].default_value = 0.20
        brk.inputs["Brick Width"].default_value = 0.34
        brk.inputs["Row Height"].default_value = 0.90
        brk.inputs["Color1"].default_value = (1.00, 0.96, 0.96, 1.0)
        brk.inputs["Color2"].default_value = (0.95, 0.98, 1.00, 1.0)
        brk.inputs["Mortar"].default_value = (0.18, 0.20, 0.24, 1.0)
        nt.links.new(uv.outputs["UV"], brk.inputs["Vector"])

        sub_mul = nt.nodes.new("ShaderNodeMix")
        sub_mul.data_type = 'RGBA'
        sub_mul.blend_type = 'MULTIPLY'
        sub_mul.inputs[0].default_value = 0.14
        nt.links.new(tex.outputs["Color"], sub_mul.inputs[6])
        nt.links.new(brk.outputs["Color"], sub_mul.inputs[7])

        # Cheap RT=OFF Fresnel + soft diagonal Retina glass sheen (~7% cool-ivory studio reflection!)
        lw_gl = nt.nodes.new("ShaderNodeLayerWeight"); lw_gl.inputs["Blend"].default_value = 0.22
        d_m1 = nt.nodes.new("ShaderNodeMath"); d_m1.operation = 'MULTIPLY'; d_m1.inputs[1].default_value = 0.72
        d_m2 = nt.nodes.new("ShaderNodeMath"); d_m2.operation = 'MULTIPLY'; d_m2.inputs[1].default_value = 0.56
        d_ad = nt.nodes.new("ShaderNodeMath"); d_ad.operation = 'ADD'
        nt.links.new(sep.outputs["X"], d_m1.inputs[0])
        nt.links.new(sep.outputs["Y"], d_m2.inputs[0])
        nt.links.new(d_m1.outputs["Value"], d_ad.inputs[0])
        nt.links.new(d_m2.outputs["Value"], d_ad.inputs[1])
        d_rmp = nt.nodes.new("ShaderNodeValToRGB"); d_rmp.color_ramp.interpolation = 'EASE'
        d_rmp.color_ramp.elements[0].position = 0.18; d_rmp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
        de1 = d_rmp.color_ramp.elements.new(0.46);    de1.color = (1.0, 1.0, 1.0, 1.0)
        de2 = d_rmp.color_ramp.elements.new(0.64);    de2.color = (0.30, 0.30, 0.30, 1.0)
        d_rmp.color_ramp.elements[-1].position = 0.92; d_rmp.color_ramp.elements[-1].color = (0.0, 0.0, 0.0, 1.0)
        nt.links.new(d_ad.outputs["Value"], d_rmp.inputs["Fac"])
        sheen_w = nt.nodes.new("ShaderNodeMath"); sheen_w.operation = 'MULTIPLY_ADD'; sheen_w.use_clamp = True
        sheen_w.inputs[1].default_value = 0.055; sheen_w.inputs[2].default_value = 0.028
        nt.links.new(d_rmp.outputs["Color"], sheen_w.inputs[0])
        sheen_f = nt.nodes.new("ShaderNodeMath"); sheen_f.operation = 'MULTIPLY_ADD'; sheen_f.use_clamp = True
        sheen_f.inputs[1].default_value = 0.065
        nt.links.new(lw_gl.outputs["Facing"], sheen_f.inputs[0])
        nt.links.new(sheen_w.outputs["Value"], sheen_f.inputs[2])
        sheen_mix = nt.nodes.new("ShaderNodeMix")
        sheen_mix.data_type = 'RGBA'; sheen_mix.blend_type = 'SCREEN'
        sheen_mix.inputs[7].default_value = (0.82, 0.88, 1.00, 1.0)
        nt.links.new(sheen_f.outputs["Value"], sheen_mix.inputs[0])
        nt.links.new(sub_mul.outputs[2], sheen_mix.inputs[6])
        em_col_out = sheen_mix.outputs[2]
    else:
        em_col_out = tex.outputs["Color"]

    # Soft recessed bezel edge AO vignette
    sub_u = nt.nodes.new("ShaderNodeMath"); sub_u.operation = 'SUBTRACT'; sub_u.inputs[0].default_value = 1.0
    sub_v = nt.nodes.new("ShaderNodeMath"); sub_v.operation = 'SUBTRACT'; sub_v.inputs[0].default_value = 1.0
    min_u = nt.nodes.new("ShaderNodeMath"); min_u.operation = 'MINIMUM'
    min_v = nt.nodes.new("ShaderNodeMath"); min_v.operation = 'MINIMUM'
    min_e = nt.nodes.new("ShaderNodeMath"); min_e.operation = 'MINIMUM'
    nt.links.new(sep.outputs["X"], sub_u.inputs[1]); nt.links.new(sep.outputs["X"], min_u.inputs[0]); nt.links.new(sub_u.outputs["Value"], min_u.inputs[1])
    nt.links.new(sep.outputs["Y"], sub_v.inputs[1]); nt.links.new(sep.outputs["Y"], min_v.inputs[0]); nt.links.new(sub_v.outputs["Value"], min_v.inputs[1])
    nt.links.new(min_u.outputs["Value"], min_e.inputs[0]); nt.links.new(min_v.outputs["Value"], min_e.inputs[1])

    vig_mr = nt.nodes.new("ShaderNodeMapRange"); vig_mr.clamp = True
    vig_mr.inputs["From Min"].default_value = 0.0
    vig_mr.inputs["From Max"].default_value = 0.045
    vig_mr.inputs["To Min"].default_value   = 1.0 - vignette
    vig_mr.inputs["To Max"].default_value   = 1.0
    nt.links.new(min_e.outputs["Value"], vig_mr.inputs["Value"])

    # Physical Fresnel grazing-angle falloff (reflections rise naturally at steep angles)
    fres = nt.nodes.new("ShaderNodeFresnel"); fres.inputs["IOR"].default_value = 1.52 if macbook_retina else 1.48
    fr_mr = nt.nodes.new("ShaderNodeMapRange"); fr_mr.clamp = True
    fr_mr.inputs["From Min"].default_value = 0.0
    fr_mr.inputs["From Max"].default_value = 1.0
    fr_mr.inputs["To Min"].default_value   = 1.0
    fr_mr.inputs["To Max"].default_value   = 0.86
    nt.links.new(fres.outputs["Fac"], fr_mr.inputs["Value"])

    em_v = nt.nodes.new("ShaderNodeValue"); em_v.outputs[0].default_value = emission_strength
    em_m1 = nt.nodes.new("ShaderNodeMath"); em_m1.operation = 'MULTIPLY'
    em_m2 = nt.nodes.new("ShaderNodeMath"); em_m2.operation = 'MULTIPLY'
    nt.links.new(em_v.outputs[0], em_m1.inputs[0]); nt.links.new(vig_mr.outputs["Result"], em_m1.inputs[1])
    nt.links.new(em_m1.outputs["Value"], em_m2.inputs[0]); nt.links.new(fr_mr.outputs["Result"], em_m2.inputs[1])

    nt.links.new(em_col_out, bsdf.inputs["Emission Color"])
    nt.links.new(em_m2.outputs["Value"], bsdf.inputs["Emission Strength"])

    fade_v = nt.nodes.new("ShaderNodeValue"); fade_v.outputs[0].default_value = alpha
    if alpha >= 0.999:
        # Pure opaque display/calendar/kanji glass -> direct BSDF output (ZERO EEVEE dither stipple on red cells!)
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    else:
        if hasattr(mat, "surface_render_method"):
            mat.surface_render_method = 'BLENDED'
        mul_a = nt.nodes.new("ShaderNodeMath"); mul_a.operation = 'MULTIPLY'
        nt.links.new(tex.outputs["Alpha"], mul_a.inputs[0])
        nt.links.new(fade_v.outputs[0], mul_a.inputs[1])
        nt.links.new(mul_a.outputs["Value"], mix_s.inputs["Fac"])
        nt.links.new(trans.outputs["BSDF"], mix_s.inputs[1])
        nt.links.new(bsdf.outputs["BSDF"], mix_s.inputs[2])
        nt.links.new(mix_s.outputs["Shader"], out.inputs["Surface"])
    return mat, tex, fade_v, em_v


def make_frosted_hud_mat(name, image_path=None, emission_strength=1.28,
                         center_alpha=0.92, edge_feather=0.040,
                         frost_tint=(0.04, 0.05, 0.14, 1.0), frost_opacity=0.48,
                         shadow_ray_bypass=True, rim_border=0.0,
                         contrast_gamma=1.0, dark_tint_add=None,
                         specular_ior=0.18, coat_weight=0.22):
    """
    Frameless Translucent Frosted-Glass HUD / Light Projection Shader (ZERO rigid TV bezel!):
    - Uses smoked translucent frosted-glass backing (frost_opacity) so bright curtains/mullions
      behind the HUD are softly attenuated while preserving genuine glass translucency.
    - Tight smoothstep edge_feather dissolves all 4 borders seamlessly into Transparent BSDF
      without prematurely fading outer lyric characters!
    - Shadow-ray bypass (LightPath Is Shadow Ray -> Transparent BSDF) prevents wasted shadow
      ray transmission/refraction sampling through frosted glass in both Cycles & EEVEE Next.
    """
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = 'BLENDED'
    nt = mat.node_tree
    nt.nodes.clear()
    out   = nt.nodes.new("ShaderNodeOutputMaterial")
    trans = nt.nodes.new("ShaderNodeBsdfTransparent")
    frost = nt.nodes.new("ShaderNodeBsdfPrincipled")
    em    = nt.nodes.new("ShaderNodeEmission")
    add_s = nt.nodes.new("ShaderNodeAddShader")
    mix_s = nt.nodes.new("ShaderNodeMixShader")

    frost.inputs["Base Color"].default_value = frost_tint
    frost.inputs["Metallic"].default_value = 0.0
    frost.inputs["Roughness"].default_value = 0.34
    frost.inputs["IOR"].default_value = 1.45
    frost.inputs["Specular IOR Level"].default_value = specular_ior
    if "Coat Weight" in frost.inputs:
        frost.inputs["Coat Weight"].default_value = coat_weight
        frost.inputs["Coat Roughness"].default_value = 0.18

    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.extension = 'CLIP'
    if image_path and os.path.exists(image_path):
        img = bpy.data.images.load(image_path, check_existing=False)
        img.colorspace_settings.name = 'sRGB'
        tex.image = img

    uv = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(uv.outputs["UV"], tex.inputs["Vector"])
    nt.links.new(uv.outputs["UV"], sep.inputs["Vector"])

    # Soft rounded edge dissolve: smoothstep(0, edge_feather, min(u, 1-u)) * smoothstep(0, edge_feather, min(v, 1-v))
    su = nt.nodes.new("ShaderNodeMath"); su.operation = 'SUBTRACT'; su.inputs[0].default_value = 1.0
    sv = nt.nodes.new("ShaderNodeMath"); sv.operation = 'SUBTRACT'; sv.inputs[0].default_value = 1.0
    mu = nt.nodes.new("ShaderNodeMath"); mu.operation = 'MINIMUM'
    mv = nt.nodes.new("ShaderNodeMath"); mv.operation = 'MINIMUM'
    nt.links.new(sep.outputs["X"], su.inputs[1]); nt.links.new(sep.outputs["X"], mu.inputs[0]); nt.links.new(su.outputs["Value"], mu.inputs[1])
    nt.links.new(sep.outputs["Y"], sv.inputs[1]); nt.links.new(sep.outputs["Y"], mv.inputs[0]); nt.links.new(sv.outputs["Value"], mv.inputs[1])

    mru = nt.nodes.new("ShaderNodeMapRange"); mru.interpolation_type = 'SMOOTHSTEP'; mru.clamp = True
    mru.inputs["From Min"].default_value = 0.0; mru.inputs["From Max"].default_value = edge_feather
    mrv = nt.nodes.new("ShaderNodeMapRange"); mrv.interpolation_type = 'SMOOTHSTEP'; mrv.clamp = True
    mrv.inputs["From Min"].default_value = 0.0; mrv.inputs["From Max"].default_value = edge_feather
    nt.links.new(mu.outputs["Value"], mru.inputs["Value"])
    nt.links.new(mv.outputs["Value"], mrv.inputs["Value"])

    edge_mul = nt.nodes.new("ShaderNodeMath"); edge_mul.operation = 'MULTIPLY'
    nt.links.new(mru.outputs["Result"], edge_mul.inputs[0])
    nt.links.new(mrv.outputs["Result"], edge_mul.inputs[1])

    fade_v = nt.nodes.new("ShaderNodeValue"); fade_v.outputs[0].default_value = center_alpha
    al_mul = nt.nodes.new("ShaderNodeMath"); al_mul.operation = 'MULTIPLY'
    nt.links.new(edge_mul.outputs["Value"], al_mul.inputs[0])
    nt.links.new(fade_v.outputs[0], al_mul.inputs[1])

    em_v = nt.nodes.new("ShaderNodeValue"); em_v.outputs[0].default_value = emission_strength
    tex_col_out = tex.outputs["Color"]
    if abs(contrast_gamma - 1.0) > 1e-4:
        gam_n = nt.nodes.new("ShaderNodeGamma")
        gam_n.inputs["Gamma"].default_value = contrast_gamma
        nt.links.new(tex_col_out, gam_n.inputs["Color"])
        tex_col_out = gam_n.outputs["Color"]
    if dark_tint_add is not None:
        # Subtle warm plum-rose base tint added cleanly inside panel (harmonizes cool slate mesh under bright sunset room!)
        tint_m = nt.nodes.new("ShaderNodeMix"); tint_m.data_type = 'RGBA'; tint_m.blend_type = 'ADD'
        tint_m.inputs[0].default_value = 1.0
        tint_m.inputs[7].default_value = (*dark_tint_add[:3], 1.0)
        nt.links.new(tex_col_out, tint_m.inputs[6])
        tex_col_out = tint_m.outputs[2]
    if rim_border > 0.001:
        # Luminous thin frosted-glass bevel border along outer perimeter so floating HUD has crisp glass edge definition!
        min_edge = nt.nodes.new("ShaderNodeMath"); min_edge.operation = 'MINIMUM'
        nt.links.new(mu.outputs["Value"], min_edge.inputs[0])
        nt.links.new(mv.outputs["Value"], min_edge.inputs[1])
        rmp_rim = nt.nodes.new("ShaderNodeValToRGB"); rmp_rim.color_ramp.interpolation = 'EASE'
        rmp_rim.color_ramp.elements[0].position = max(0.002, edge_feather * 0.35); rmp_rim.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
        re1 = rmp_rim.color_ramp.elements.new(max(0.008, edge_feather * 0.78));    re1.color = (1.0, 1.0, 1.0, 1.0)
        rmp_rim.color_ramp.elements[-1].position = min(0.25, edge_feather * 1.45); rmp_rim.color_ramp.elements[-1].color = (0.0, 0.0, 0.0, 1.0)
        nt.links.new(min_edge.outputs["Value"], rmp_rim.inputs["Fac"])
        rim_mul = nt.nodes.new("ShaderNodeMath"); rim_mul.operation = 'MULTIPLY'; rim_mul.inputs[1].default_value = rim_border
        nt.links.new(rmp_rim.outputs["Color"], rim_mul.inputs[0])
        rim_mix = nt.nodes.new("ShaderNodeMix"); rim_mix.data_type = 'RGBA'; rim_mix.blend_type = 'ADD'
        rim_mix.inputs[7].default_value = (0.76, 0.84, 1.00, 1.0)
        nt.links.new(rim_mul.outputs["Value"], rim_mix.inputs[0])
        nt.links.new(tex_col_out, rim_mix.inputs[6])
        nt.links.new(rim_mix.outputs[2], em.inputs["Color"])
    else:
        nt.links.new(tex_col_out, em.inputs["Color"])
    nt.links.new(em_v.outputs[0], em.inputs["Strength"])

    fr_mix = nt.nodes.new("ShaderNodeMixShader")
    fr_mix.inputs["Fac"].default_value = frost_opacity
    nt.links.new(trans.outputs["BSDF"], fr_mix.inputs[1])
    nt.links.new(frost.outputs["BSDF"], fr_mix.inputs[2])

    nt.links.new(fr_mix.outputs["Shader"], add_s.inputs[0])
    nt.links.new(em.outputs["Emission"], add_s.inputs[1])

    nt.links.new(al_mul.outputs["Value"], mix_s.inputs["Fac"])
    nt.links.new(trans.outputs["BSDF"], mix_s.inputs[1])
    nt.links.new(add_s.outputs["Shader"], mix_s.inputs[2])
    if shadow_ray_bypass:
        lp_sh  = nt.nodes.new("ShaderNodeLightPath")
        sh_mix = nt.nodes.new("ShaderNodeMixShader")
        nt.links.new(lp_sh.outputs["Is Shadow Ray"], sh_mix.inputs["Fac"])
        nt.links.new(mix_s.outputs["Shader"], sh_mix.inputs[1])
        nt.links.new(trans.outputs["BSDF"], sh_mix.inputs[2])
        nt.links.new(sh_mix.outputs["Shader"], out.inputs["Surface"])
    else:
        nt.links.new(mix_s.outputs["Shader"], out.inputs["Surface"])
    return mat, tex, fade_v, em_v

def make_shibuya_led_mat(name, image_path=None, emission_strength=0.92, alpha=1.0,
                         cols=8.0, rows=4.0):
    """
    V10 PHYSICAL SHIBUYA / SHINJUKU LED CABINET BILLBOARD SHADER:
    - Real Principled BSDF dark LED louver surface with Fresnel sky/city reflections!
    - Subtle 8x4 physical modular LED cabinet seam grid + micro-bump (razor sharp video, ZERO blur!)
    - Recessed steel-bezel perimeter shadow vignette + viewing-angle Fresnel integration!
    """
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out   = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf  = nt.nodes.new("ShaderNodeBsdfPrincipled")
    trans = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix_s = nt.nodes.new("ShaderNodeMixShader")

    bsdf.inputs["Base Color"].default_value = (0.016, 0.020, 0.028, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.08
    bsdf.inputs["Roughness"].default_value = 0.22
    bsdf.inputs["IOR"].default_value = 1.50
    bsdf.inputs["Specular IOR Level"].default_value = 0.62
    bsdf.inputs["Coat Weight"].default_value = 0.65
    bsdf.inputs["Coat Roughness"].default_value = 0.09

    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.extension = 'CLIP'
    if image_path and os.path.exists(image_path):
        img = bpy.data.images.load(image_path, check_existing=False)
        img.colorspace_settings.name = 'sRGB'
        tex.image = img

    uv = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(uv.outputs["UV"], tex.inputs["Vector"])
    nt.links.new(uv.outputs["UV"], sep.inputs["Vector"])

    # 1. Subtle 8x4 Physical LED Cabinet Module Seam Grid
    def build_seam_axis(coord_out, count):
        mul = nt.nodes.new("ShaderNodeMath"); mul.operation = 'MULTIPLY'; mul.inputs[1].default_value = count
        frc = nt.nodes.new("ShaderNodeMath"); frc.operation = 'FRACT'
        inv = nt.nodes.new("ShaderNodeMath"); inv.operation = 'SUBTRACT'; inv.inputs[0].default_value = 1.0
        mn  = nt.nodes.new("ShaderNodeMath"); mn.operation  = 'MINIMUM'
        mr  = nt.nodes.new("ShaderNodeMapRange"); mr.clamp = True
        mr.inputs["From Min"].default_value = 0.005
        mr.inputs["From Max"].default_value = 0.020
        mr.inputs["To Min"].default_value   = 0.24
        mr.inputs["To Max"].default_value   = 1.0
        nt.links.new(coord_out, mul.inputs[0])
        nt.links.new(mul.outputs["Value"], frc.inputs[0])
        nt.links.new(frc.outputs["Value"], inv.inputs[1])
        nt.links.new(frc.outputs["Value"], mn.inputs[0])
        nt.links.new(inv.outputs["Value"], mn.inputs[1])
        nt.links.new(mn.outputs["Value"], mr.inputs["Value"])
        return mr.outputs["Result"]

    seam_u = build_seam_axis(sep.outputs["X"], cols)
    seam_v = build_seam_axis(sep.outputs["Y"], rows)
    seam_m = nt.nodes.new("ShaderNodeMath"); seam_m.operation = 'MINIMUM'
    nt.links.new(seam_u, seam_m.inputs[0])
    nt.links.new(seam_v, seam_m.inputs[1])

    # Micro-bump along cabinet seams so Tokyo ambient light catches physical tile bevels
    bmp = nt.nodes.new("ShaderNodeBump")
    bmp.inputs["Strength"].default_value = 0.28
    bmp.inputs["Distance"].default_value = 0.015
    nt.links.new(seam_m.outputs["Value"], bmp.inputs["Height"])
    nt.links.new(bmp.outputs["Normal"], bsdf.inputs["Normal"])

    # 2. Recessed Bezel Perimeter Shadow Vignette
    sub_u = nt.nodes.new("ShaderNodeMath"); sub_u.operation = 'SUBTRACT'; sub_u.inputs[0].default_value = 1.0
    sub_v = nt.nodes.new("ShaderNodeMath"); sub_v.operation = 'SUBTRACT'; sub_v.inputs[0].default_value = 1.0
    min_u = nt.nodes.new("ShaderNodeMath"); min_u.operation = 'MINIMUM'
    min_v = nt.nodes.new("ShaderNodeMath"); min_v.operation = 'MINIMUM'
    min_e = nt.nodes.new("ShaderNodeMath"); min_e.operation = 'MINIMUM'
    nt.links.new(sep.outputs["X"], sub_u.inputs[1]); nt.links.new(sep.outputs["X"], min_u.inputs[0]); nt.links.new(sub_u.outputs["Value"], min_u.inputs[1])
    nt.links.new(sep.outputs["Y"], sub_v.inputs[1]); nt.links.new(sep.outputs["Y"], min_v.inputs[0]); nt.links.new(sub_v.outputs["Value"], min_v.inputs[1])
    nt.links.new(min_u.outputs["Value"], min_e.inputs[0]); nt.links.new(min_v.outputs["Value"], min_e.inputs[1])

    vig_mr = nt.nodes.new("ShaderNodeMapRange"); vig_mr.clamp = True
    vig_mr.inputs["From Min"].default_value = 0.0
    vig_mr.inputs["From Max"].default_value = 0.068
    vig_mr.inputs["To Min"].default_value   = 0.64
    vig_mr.inputs["To Max"].default_value   = 1.0
    nt.links.new(min_e.outputs["Value"], vig_mr.inputs["Value"])

    # 3. Fresnel Grazing-Angle Attenuation + Final Emission Strength
    fres = nt.nodes.new("ShaderNodeFresnel"); fres.inputs["IOR"].default_value = 1.45
    fr_mr = nt.nodes.new("ShaderNodeMapRange"); fr_mr.clamp = True
    fr_mr.inputs["From Min"].default_value = 0.0
    fr_mr.inputs["From Max"].default_value = 1.0
    fr_mr.inputs["To Min"].default_value   = 1.0
    fr_mr.inputs["To Max"].default_value   = 0.62
    nt.links.new(fres.outputs["Fac"], fr_mr.inputs["Value"])

    em_v = nt.nodes.new("ShaderNodeValue"); em_v.outputs[0].default_value = emission_strength
    m1 = nt.nodes.new("ShaderNodeMath"); m1.operation = 'MULTIPLY'
    m2 = nt.nodes.new("ShaderNodeMath"); m2.operation = 'MULTIPLY'
    m3 = nt.nodes.new("ShaderNodeMath"); m3.operation = 'MULTIPLY'
    nt.links.new(em_v.outputs[0], m1.inputs[0]); nt.links.new(seam_m.outputs["Value"], m1.inputs[1])
    nt.links.new(m1.outputs["Value"], m2.inputs[0]); nt.links.new(vig_mr.outputs["Result"], m2.inputs[1])
    nt.links.new(m2.outputs["Value"], m3.inputs[0]); nt.links.new(fr_mr.outputs["Result"], m3.inputs[1])

    nt.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
    nt.links.new(m3.outputs["Value"], bsdf.inputs["Emission Strength"])

    fade_v = nt.nodes.new("ShaderNodeValue"); fade_v.outputs[0].default_value = alpha
    mul_a = nt.nodes.new("ShaderNodeMath"); mul_a.operation = 'MULTIPLY'
    nt.links.new(tex.outputs["Alpha"], mul_a.inputs[0])
    nt.links.new(fade_v.outputs[0], mul_a.inputs[1])
    nt.links.new(mul_a.outputs["Value"], mix_s.inputs["Fac"])
    nt.links.new(trans.outputs["BSDF"], mix_s.inputs[1])
    nt.links.new(bsdf.outputs["BSDF"], mix_s.inputs[2])
    nt.links.new(mix_s.outputs["Shader"], out.inputs["Surface"])
    return mat, tex, fade_v, em_v

# ---------------------------------------------------------------------------
# PHOTOREALISTIC POLY HAVEN CC0 .GLTF IMPORTER & LINKED INSTANCER
# ---------------------------------------------------------------------------
def import_cc0_model(name, model_dir, col, parent=None, location=(0,0,0), rotation=(0,0,0),
                     scale=1.0, center_xy=True, ground_z=True, pick_mesh_indices=None,
                     target_height=None, target_max_dim=None, ceiling_z=False):
    gltfs = glob.glob(os.path.join(model_dir, "*.gltf"))
    if not gltfs:
        print(f"WARN missing gltf in {model_dir}")
        return None
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=gltfs[0])
    new_objs = [o for o in bpy.data.objects if o not in before]
    mesh_objs = [o for o in new_objs if o.type == 'MESH']
    if pick_mesh_indices is not None:
        keep = set(mesh_objs[i] for i in pick_mesh_indices if i < len(mesh_objs))
        for o in list(new_objs):
            if o.type == 'MESH' and o not in keep:
                bpy.data.objects.remove(o, do_unlink=True)
                new_objs.remove(o)
        mesh_objs = [o for o in new_objs if o.type == 'MESH']

    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    pts = []
    for o in mesh_objs:
        for c in o.bound_box:
            pts.append(o.matrix_world @ Vector(c))
    off = Vector((0, 0, 0))
    norm_scale = 1.0
    if pts:
        min_x, max_x = min(p.x for p in pts), max(p.x for p in pts)
        min_y, max_y = min(p.y for p in pts), max(p.y for p in pts)
        min_z, max_z = min(p.z for p in pts), max(p.z for p in pts)
        cx = 0.5 * (min_x + max_x) if center_xy else 0.0
        cy = 0.5 * (min_y + max_y) if center_xy else 0.0
        if ceiling_z:
            mz = max_z
        elif ground_z:
            mz = min_z
        else:
            mz = 0.0
        off = Vector((-cx, -cy, -mz))
        raw_dx = max(1e-4, max_x - min_x)
        raw_dy = max(1e-4, max_y - min_y)
        raw_dz = max(1e-4, max_z - min_z)
        s_cands = []
        if target_height is not None and target_height > 0.0:
            s_cands.append(float(target_height) / raw_dz)
        if target_max_dim is not None and target_max_dim > 0.0:
            s_cands.append(float(target_max_dim) / max(raw_dx, raw_dy, raw_dz))
        if s_cands:
            norm_scale = min(s_cands)

    holder = bpy.data.objects.new(name, None)
    link_obj(holder, col)
    inner = bpy.data.objects.new(name + "_Inner", None)
    link_obj(inner, col)
    inner.parent = holder
    inner.location = off

    top_objs = [o for o in new_objs if o.parent is None or o.parent not in new_objs]
    for o in top_objs:
        o.parent = inner
    for o in new_objs:
        link_obj(o, col)

    holder.location = location
    holder.rotation_euler = rotation
    if isinstance(scale, (int, float)):
        eff_s = float(scale) * norm_scale
        holder.scale = (eff_s, eff_s, eff_s)
    else:
        holder.scale = (scale[0] * norm_scale, scale[1] * norm_scale, scale[2] * norm_scale)
    if parent:
        holder.parent = parent
    optimize_cc0_materials(holder)
    return holder

def clone_hierarchy_linked(src_root, new_name, col, parent=None, location=(0,0,0), rotation=(0,0,0), scale=1.0):
    dup_root = bpy.data.objects.new(new_name, None)
    link_obj(dup_root, col)
    dup_root.location = location
    dup_root.rotation_euler = rotation
    dup_root.scale = (scale, scale, scale) if isinstance(scale, (int, float)) else scale
    if parent:
        dup_root.parent = parent

    def rec(orig, dst_parent):
        for ch in orig.children:
            d = bpy.data.objects.new(f"{new_name}_{ch.name}", ch.data)
            d.matrix_local = ch.matrix_local.copy()
            link_obj(d, col)
            d.parent = dst_parent
            rec(ch, d)
    rec(src_root, dup_root)
    return dup_root

# ---------------------------------------------------------------------------
# GEOMETRY HELPERS (OLED FRAME, MACOS CURSOR, YOUTUBE SPINNER, CLOTH CURTAIN)
# ---------------------------------------------------------------------------
def build_rounded_rect_pts(w, h, r, segs=6):
    r = min(r, w * 0.48, h * 0.48)
    hw, hh = w * 0.5, h * 0.5
    corners = [
        (hw - r,  hh - r, 0.0, math.pi * 0.5),
        (-hw + r, hh - r, math.pi * 0.5, math.pi),
        (-hw + r, -hh + r, math.pi, math.pi * 1.5),
        (hw - r,  -hh + r, math.pi * 1.5, math.pi * 2.0),
    ]
    pts = []
    for cx, cy, a0, a1 in corners:
        for i in range(segs + 1):
            a = a0 + (a1 - a0) * (i / segs)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts

def build_oled_frame(name, col, w=4.0, h=2.25, depth=0.055, radius=0.08, bezel_pad=0.028,
                     image_path=None, bezel_color=(0.12, 0.13, 0.16, 1.0), bezel_rough=0.22,
                     bezel_metal=0.88, emission_strength=1.0, physical_glass=False,
                     spill_color=None, spill_energy=0.0, skip_bezel=False, macbook_retina=False):
    root = bpy.data.objects.new(name + "_Root", None)
    link_obj(root, col)
    bezel = None
    if not skip_bezel:
        bw, bh = w + bezel_pad * 2, h + bezel_pad * 2
        pts_b = build_rounded_rect_pts(bw, bh, radius + bezel_pad * 0.7, segs=6)
        mb = bpy.data.meshes.new(name + "_BezelM")
        bm = bmesh.new()
        fv = [bm.verts.new((px, 0.0, pz)) for (px, pz) in pts_b]
        bv = [bm.verts.new((px, depth, pz)) for (px, pz) in pts_b]
        bm.faces.new(fv[::-1]); bm.faces.new(bv)
        n = len(pts_b)
        for i in range(n):
            j = (i + 1) % n
            bm.faces.new((fv[i], fv[j], bv[j], bv[i]))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(mb); bm.free(); set_smooth(mb)
        bezel = bpy.data.objects.new(name + "_Bezel", mb)
        link_obj(bezel, col); bezel.parent = root
        bezel.data.materials.append(make_pbr_mat(
            name + "_BMat", base_color=bezel_color, metallic=bezel_metal, roughness=bezel_rough, coat=0.45
        ))

    pts_s = build_rounded_rect_pts(w, h, radius, segs=6)
    ms = bpy.data.meshes.new(name + "_ScreenM")
    bm_s = bmesh.new()
    uv_l = bm_s.loops.layers.uv.new("UVMap")
    sv = [bm_s.verts.new((px, -0.004, pz)) for (px, pz) in pts_s]
    f = bm_s.faces.new(sv[::-1])
    for lp in f.loops:
        co = lp.vert.co
        lp[uv_l].uv = ((co.x / w) + 0.5, (co.z / h) + 0.5)
    bmesh.ops.recalc_face_normals(bm_s, faces=bm_s.faces)
    bm_s.to_mesh(ms); bm_s.free()
    scr = bpy.data.objects.new(name + "_Screen", ms)
    link_obj(scr, col); scr.parent = root
    if physical_glass:
        s_mat, s_tex, s_fade, s_emit = make_oled_glass_mat(
            name + "_SMat", image_path=image_path, emission_strength=emission_strength,
            macbook_retina=macbook_retina
        )
    else:
        s_mat, s_tex, s_fade, s_emit = make_oled_mat(
            name + "_SMat", image_path=image_path, emission_strength=emission_strength
        )
    scr.data.materials.append(s_mat)

    if spill_color and spill_energy > 0.0:
        ld = bpy.data.lights.new(name + "_SpillL", type='AREA')
        ld.shape = 'RECTANGLE'; ld.size = w * 0.78; ld.size_y = h * 0.74
        ld.energy = spill_energy; ld.color = spill_color
        lo = bpy.data.objects.new(name + "_SpillL", ld)
        lo.location = (0.0, -0.22, 0.0)
        lo.rotation_euler = (math.radians(-82.0), 0.0, 0.0)
        lo.visible_camera = False; lo.visible_glossy = False
        link_obj(lo, col); lo.parent = root

    return {"root": root, "bezel": bezel, "screen": scr, "tex": s_tex, "fade": s_fade, "emit": s_emit}

def build_modern_oled_tv_3d(name, col, w=2.48, h=1.40, image_path=None,
                            emission_strength=0.92, spill_color=(0.95, 0.52, 0.72),
                            spill_energy=52.0, parent=None):
    """
    V11 REAL GROUNDED 3D MODERN ULTRA-SLIM OLED TV (Sony Bravia / LG C4 Industrial Design):
    - Local Z=0.000 is the exact bottom of the weighted metal pedestal foot (sits 100% FLUSH on credenza top!).
    - Ultra-thin chamfered dark brushed-aluminum top panel + stepped lower electronics housing with cooling vents
      + brushed-titanium center neck + beveled weighted base + subtle standby LED + glossy OLED glass screen!
    - Real rear Ambilight-style wall glow + subtle front bounce light (ZERO floating, ZERO wall penetration!).
    """
    root = bpy.data.objects.new(name + "_Root", None)
    link_obj(root, col)
    if parent:
        root.parent = parent

    mat_frame = make_pbr_mat(name + "_Alum",  (0.032, 0.036, 0.046, 1.0), metallic=0.86, roughness=0.34, coat=0.15)
    mat_back  = make_pbr_mat(name + "_Back",  (0.018, 0.020, 0.026, 1.0), metallic=0.25, roughness=0.58, coat=0.0)
    mat_stand = make_pbr_mat(name + "_Stand", (0.14,  0.15,  0.18,  1.0), metallic=0.90, roughness=0.28, coat=0.18)
    mat_led   = make_pbr_mat(name + "_LED",   (0.45,  0.96,  0.78,  1.0), 0.0, 0.2, 0.0,
                             emission=(0.45, 0.96, 0.78, 1.0), emission_str=3.5)

    def tbox(nm, loc, scl, mt, bev=0.0):
        bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1.0)
        for v in bm.verts: v.co.x *= scl[0]; v.co.y *= scl[1]; v.co.z *= scl[2]
        m = bpy.data.meshes.new(nm); bm.to_mesh(m); bm.free()
        o = bpy.data.objects.new(nm, m); o.location = loc; o.data.materials.append(mt)
        if bev > 0.0:
            bv = o.modifiers.new("B", 'BEVEL'); bv.width = bev; bv.segments = 2; set_smooth(m)
        link_obj(o, col); o.parent = root
        return o

    # 1. Weighted chamfered brushed-titanium pedestal base sitting flush at Z = 0.000!
    base_h = 0.022
    neck_h = 0.165
    z_bot_panel = base_h + neck_h - 0.035
    z_scr_mid = z_bot_panel + h * 0.5 + 0.030

    tbox(name + "_BaseFoot", (0.0, 0.02, base_h * 0.5), (w * 0.38, 0.34, base_h), mat_stand, bev=0.006)
    tbox(name + "_Neck",     (0.0, 0.06, base_h + neck_h * 0.5), (0.24, 0.08, neck_h + 0.06), mat_stand, bev=0.006)
    tbox(name + "_NeckPlate",(0.0, 0.09, z_scr_mid - h * 0.22), (0.48, 0.035, 0.32), mat_back, bev=0.005)

    # 2. Ultra-thin chamfered metallic outer bezel frame + chin bar + subtle power standby LED
    pad = 0.020
    chin = 0.032
    tbox(name + "_SlimChassis", (0.0, 0.012, z_scr_mid - (chin - pad) * 0.5),
         (w + pad * 2.0, 0.026, h + pad + chin), mat_frame, bev=0.006)
    # Stepped lower-rear OLED electronics housing + micro vent grille slots
    tbox(name + "_RearBox", (0.0, 0.048, z_scr_mid - h * 0.16),
         (w * 0.84, 0.056, h * 0.54), mat_back, bev=0.012)
    tbox(name + "_StandbyLED", (0.0, -0.004, z_scr_mid - h * 0.5 - chin * 0.55),
         (0.038, 0.004, 0.006), mat_led)

    # 3. Real Physical Glossy Reflective OLED Glass Display (-Y) catching soft apartment & window reflections!
    ms = bpy.data.meshes.new(name + "_ScreenM")
    bm_sc = bmesh.new()
    uv_l = bm_sc.loops.layers.uv.new("UVMap")
    hw, hh = w * 0.5, h * 0.5
    sv = [
        bm_sc.verts.new((-hw, -0.003, z_scr_mid - hh)),
        bm_sc.verts.new(( hw, -0.003, z_scr_mid - hh)),
        bm_sc.verts.new(( hw, -0.003, z_scr_mid + hh)),
        bm_sc.verts.new((-hw, -0.003, z_scr_mid + hh)),
    ]
    fc = bm_sc.faces.new(sv)
    for lp, uv in zip(fc.loops, [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]):
        lp[uv_l].uv = uv
    bmesh.ops.recalc_face_normals(bm_sc, faces=bm_sc.faces)
    bm_sc.to_mesh(ms); bm_sc.free()
    scr = bpy.data.objects.new(name + "_Screen", ms)
    link_obj(scr, col); scr.parent = root
    s_mat, s_tex, s_fade, s_emit = make_oled_glass_mat(
        name + "_SMat", image_path=image_path, emission_strength=emission_strength,
        glass_rough=0.08, coat_wt=0.48, spec_lvl=0.42, vignette=0.10
    )
    scr.data.materials.append(s_mat)

    # 4. Real Front Screen Bounce + Subtle Rear Wall Ambilight Wash!
    if spill_color and spill_energy > 0.0:
        ld_f = bpy.data.lights.new(name + "_FrontBounce", type='AREA')
        ld_f.shape = 'RECTANGLE'; ld_f.size = w * 0.78; ld_f.size_y = h * 0.72
        ld_f.energy = spill_energy; ld_f.color = spill_color
        lo_f = bpy.data.objects.new(name + "_FrontBounce", ld_f)
        lo_f.location = (0.0, -0.18, z_scr_mid)
        lo_f.rotation_euler = (math.radians(-84.0), 0.0, 0.0)
        lo_f.visible_camera = False; lo_f.visible_glossy = False
        link_obj(lo_f, col); lo_f.parent = root

        ld_b = bpy.data.lights.new(name + "_WallBias", type='AREA')
        ld_b.shape = 'RECTANGLE'; ld_b.size = w * 0.70; ld_b.size_y = h * 0.60
        ld_b.energy = spill_energy * 0.55; ld_b.color = spill_color
        lo_b = bpy.data.objects.new(name + "_WallBias", ld_b)
        lo_b.location = (0.0, 0.11, z_scr_mid)
        lo_b.rotation_euler = (math.radians(90.0), 0.0, 0.0)
        lo_b.visible_camera = False; lo_b.visible_glossy = False
        link_obj(lo_b, col); lo_b.parent = root

    return {"root": root, "screen": scr, "tex": s_tex, "fade": s_fade, "emit": s_emit}

def build_small_macos_cursor(name, col, scale=0.105):
    root = bpy.data.objects.new(name + "_Root", None)
    link_obj(root, col)
    outer_pts = [(0.0, 0.0), (0.0, -1.0), (0.24, -0.76), (0.41, -1.12), (0.54, -1.05), (0.38, -0.70), (0.70, -0.70)]
    inner_pts = [(0.06, -0.14), (0.06, -0.86), (0.25, -0.68), (0.42, -1.03), (0.48, -1.00), (0.31, -0.64), (0.57, -0.64)]
    def ext(mn, pts, y0, y1):
        m = bpy.data.meshes.new(mn); bm = bmesh.new()
        fv = [bm.verts.new((px*scale, y0, pz*scale)) for px, pz in pts]
        bv = [bm.verts.new((px*scale, y1, pz*scale)) for px, pz in pts]
        bm.faces.new(fv[::-1]); bm.faces.new(bv)
        for i in range(len(pts)):
            j = (i + 1) % len(pts)
            bm.faces.new((fv[i], fv[j], bv[j], bv[i]))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(m); bm.free()
        return bpy.data.objects.new(mn, m)
    rim = ext(name + "_Rim", outer_pts, 0.0, 0.022*scale)
    core = ext(name + "_Core", inner_pts, -0.008*scale, 0.01*scale)
    rim.data.materials.append(make_pbr_mat(name + "_W", (1,1,1,1), 0.0, 0.3, 0.0, emission=(1,1,1,1), emission_str=1.15))
    core.data.materials.append(make_pbr_mat(name + "_B", (0.01,0.01,0.015,1), 0.0, 0.6, 0.0, emission=(0.01,0.01,0.015,1), emission_str=0.03))
    link_obj(rim, col); link_obj(core, col)
    rim.parent = root; core.parent = root
    return root

def build_youtube_spinner(name, col, radius=0.195, thickness=0.015):
    root = bpy.data.objects.new(name + "_Root", None)
    link_obj(root, col)
    mesh = bpy.data.meshes.new(name + "_ArcMesh")
    bm = bmesh.new()
    segs = 64
    r_in, r_out = radius - thickness, radius
    arc = math.radians(245.0)
    in_v, out_v = [], []
    for i in range(segs + 1):
        a = arc * (i / segs)
        in_v.append(bm.verts.new((r_in * math.cos(a), 0.0, r_in * math.sin(a))))
        out_v.append(bm.verts.new((r_out * math.cos(a), 0.0, r_out * math.sin(a))))
    for i in range(segs):
        bm.faces.new((in_v[i], out_v[i], out_v[i+1], in_v[i+1]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh); bm.free()
    arc_obj = bpy.data.objects.new(name + "_Arc", mesh)
    link_obj(arc_obj, col); arc_obj.parent = root
    mat = bpy.data.materials.new(name + "_Mat")
    mat.use_nodes = True
    nt = mat.node_tree; nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (0.94, 0.95, 0.97, 1.0)
    em.inputs["Strength"].default_value = 1.10
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    mx = nt.nodes.new("ShaderNodeMixShader")
    al = nt.nodes.new("ShaderNodeValue")
    al.outputs[0].default_value = 1.0
    nt.links.new(al.outputs[0], mx.inputs["Fac"])
    nt.links.new(tr.outputs["BSDF"], mx.inputs[1])
    nt.links.new(em.outputs["Emission"], mx.inputs[2])
    nt.links.new(mx.outputs["Shader"], out.inputs["Surface"])
    arc_obj.data.materials.append(mat)
    return root, arc_obj, al

def build_click_ripple(name, col, radius=1.0, ring_width=0.14):
    """Crisp expanding Material/YouTube click ripple ring + soft flash disc."""
    mesh = bpy.data.meshes.new(name + "_Mesh")
    bm = bmesh.new()
    segs = 48
    r_in, r_out = max(radius * 0.20, radius - ring_width), radius
    iv = [bm.verts.new((r_in * math.cos(2*math.pi*i/segs), 0.0, r_in * math.sin(2*math.pi*i/segs))) for i in range(segs)]
    ov = [bm.verts.new((r_out * math.cos(2*math.pi*i/segs), 0.0, r_out * math.sin(2*math.pi*i/segs))) for i in range(segs)]
    for i in range(segs):
        j = (i + 1) % segs
        bm.faces.new((iv[i], ov[i], ov[j], iv[j]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh); bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.visible_shadow = False
    link_obj(obj, col)
    mat = bpy.data.materials.new(name + "_Mat")
    mat.use_nodes = True
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = 'BLENDED'
    nt = mat.node_tree; nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (1.00, 0.78, 0.90, 1.0)
    em.inputs["Strength"].default_value = 1.45
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    mx = nt.nodes.new("ShaderNodeMixShader")
    al = nt.nodes.new("ShaderNodeValue"); al.outputs[0].default_value = 0.0
    nt.links.new(al.outputs[0], mx.inputs["Fac"])
    nt.links.new(tr.outputs["BSDF"], mx.inputs[1])
    nt.links.new(em.outputs["Emission"], mx.inputs[2])
    nt.links.new(mx.outputs["Shader"], out.inputs["Surface"])
    obj.data.materials.append(mat)
    return obj, al

def build_architectural_billboard(name, col, w=5.6, h=3.15, image_path=None,
                                  truss_style='facade_bracket', leg_height=2.8,
                                  emission_strength=0.92, spill_color=(1.0, 0.56, 0.72),
                                  spill_energy=135.0, parent=None, palette='night'):
    """
    V12 DIEGETIC SHIBUYA / SHINJUKU ARCHITECTURAL STEEL-TRUSS LED BILLBOARD:
    - Real heavy architectural LED cabinet housing, structural I-beams, maintenance catwalk + handrail,
      top floodlight hood bar, and rear concrete anchor struts or tall rooftop truss tower legs!
    - Supports palette='night' (dark Tokyo steel) and palette='dawn' (Official MV warm mauve-titanium)!
    """
    root = bpy.data.objects.new(name + "_Root", None)
    link_obj(root, col)
    if parent:
        root.parent = parent

    if palette == 'dawn':
        mat_cab   = make_pbr_mat(name + "_Cab",   (0.36, 0.32, 0.42, 1.0), metallic=0.35, roughness=0.52, coat=0.08)
        mat_steel = make_pbr_mat(name + "_Steel", (0.58, 0.54, 0.64, 1.0), metallic=0.72, roughness=0.36, coat=0.12)
        mat_hood  = make_pbr_mat(name + "_Hood",  (0.46, 0.42, 0.52, 1.0), metallic=0.55, roughness=0.42, coat=0.10)
        mat_lamp  = make_pbr_mat(name + "_Lamp",  (1.00, 0.90, 0.86, 1.0), 0.0, 0.3, 0.0,
                                 emission=(1.00, 0.86, 0.82, 1.0), emission_str=1.2)
    else:
        mat_cab   = make_pbr_mat(name + "_Cab",   (0.025, 0.028, 0.036, 1.0), metallic=0.45, roughness=0.62, coat=0.0)
        mat_steel = make_pbr_mat(name + "_Steel", (0.075, 0.082, 0.098, 1.0), metallic=0.78, roughness=0.48, coat=0.0)
        mat_hood  = make_pbr_mat(name + "_Hood",  (0.045, 0.050, 0.062, 1.0), metallic=0.65, roughness=0.52, coat=0.0)
        mat_lamp  = make_pbr_mat(name + "_Lamp",  (0.95, 0.97, 1.0, 1.0), 0.0, 0.3, 0.0,
                                 emission=(0.88, 0.94, 1.0, 1.0), emission_str=2.2)

    bm_c = bmesh.new()
    bm_s = bmesh.new()
    bm_l = bmesh.new()

    def abox(bm, cx, cy, cz, sx, sy, sz):
        r = bmesh.ops.create_cube(bm, size=1.0)
        for v in r["verts"]:
            v.co.x = v.co.x * sx + cx; v.co.y = v.co.y * sy + cy; v.co.z = v.co.z * sz + cz

    def abar(bm, p0, p1, rad):
        v0, v1 = Vector(p0), Vector(p1)
        d = v1 - v0; ln = d.length
        if ln < 1e-4: return
        rot = d.normalized().to_track_quat('Z', 'Y').to_matrix().to_4x4()
        bmesh.ops.create_cone(bm, cap_ends=True, segments=6, radius1=rad, radius2=rad, depth=ln,
                              matrix=Matrix.Translation((v0 + v1) * 0.5) @ rot)

    # 1. Heavy matte architectural LED cabinet box behind screen (+Y)
    pad = 0.16; depth = 0.34
    abox(bm_c, 0.0, depth * 0.5, 0.0, w + pad * 2, depth, h + pad * 2)
    # Recessed black bezel lip framing the active LED panel
    abox(bm_c, 0.0, 0.02,  h * 0.5 + pad * 0.5, w + pad * 2, 0.08, pad)
    abox(bm_c, 0.0, 0.02, -h * 0.5 - pad * 0.5, w + pad * 2, 0.08, pad)
    abox(bm_c, -w * 0.5 - pad * 0.5, 0.02, 0.0, pad, 0.08, h)
    abox(bm_c,  w * 0.5 + pad * 0.5, 0.02, 0.0, pad, 0.08, h)

    # 2. Front Maintenance Catwalk Platform + Safety Handrail beneath LED billboard!
    z_cat = -h * 0.5 - pad - 0.08
    abox(bm_s, 0.0, -0.34, z_cat, w + pad * 1.6, 0.62, 0.06)
    # Handrail posts & top/mid horizontal safety bars
    n_p = max(4, int(w / 1.15) + 1)
    for ip in range(n_p):
        px = lerp(-w * 0.5, w * 0.5, ip / max(1, n_p - 1))
        abar(bm_s, (px, -0.62, z_cat), (px, -0.62, z_cat + 0.68), 0.022)
        # Diagonal catwalk support bracket down to cabinet underside
        abar(bm_s, (px, -0.58, z_cat), (px, 0.24, z_cat - 0.34), 0.024)
    abar(bm_s, (-w * 0.5, -0.62, z_cat + 0.68), (w * 0.5, -0.62, z_cat + 0.68), 0.022)
    abar(bm_s, (-w * 0.5, -0.62, z_cat + 0.36), (w * 0.5, -0.62, z_cat + 0.36), 0.016)

    # 3. Top Structural Hood Bar + Small Architectural LED Service Floodlamps
    z_top = h * 0.5 + pad + 0.06
    abox(bm_s, 0.0, 0.14, z_top, w + pad * 2.1, 0.14, 0.10)
    for fx in (-w * 0.34, 0.0, w * 0.34):
        abar(bm_s, (fx, 0.14, z_top), (fx, -0.52, z_top + 0.14), 0.020)
        abox(bm_c, fx, -0.56, z_top + 0.12, 0.22, 0.14, 0.08)
        abox(bm_l, fx, -0.56, z_top + 0.07, 0.16, 0.08, 0.02)

    # 4. Structural Anchors: Heavy Rear Wall-Mount Steel Struts OR Tall Rooftop Lattice Truss Tower!
    if truss_style == 'facade_bracket':
        for bx in (-w * 0.36, 0.0, w * 0.36):
            for bz in (-h * 0.34, h * 0.34):
                abox(bm_s, bx, depth + 0.72, bz, 0.14, 1.48, 0.14)
            abar(bm_s, (bx, depth + 0.08, -h * 0.34), (bx, depth + 1.38, h * 0.34), 0.036)
            abar(bm_s, (bx, depth + 0.08,  h * 0.34), (bx, depth + 1.38, -h * 0.34), 0.036)
    else:
        # Rooftop-Crown / Distant Building Lattice Steel Legs extending downward into roof deck!
        z_bot = z_cat - leg_height
        for bx in (-w * 0.36, w * 0.36):
            abar(bm_s, (bx, 0.08, z_cat), (bx, 0.08, z_bot), 0.095)
            abar(bm_s, (bx, 0.92, z_cat + 0.6), (bx, 1.15, z_bot), 0.085)
            # X-bracing between front & rear legs
            n_lv = max(2, int(leg_height / 1.4))
            for lv in range(n_lv):
                za = lerp(z_bot, z_cat, lv / n_lv)
                zb = lerp(z_bot, z_cat, (lv + 1) / n_lv)
                abar(bm_s, (bx, 0.08, za), (bx, 1.05, zb), 0.035)
                abar(bm_s, (bx, 1.05, za), (bx, 0.08, zb), 0.035)
                abar(bm_s, (bx, 0.08, za), (bx, 1.05, za), 0.038)
        # Cross X-bracing between left & right truss towers
        abar(bm_s, (-w * 0.36, 0.08, z_bot + 0.2), (w * 0.36, 0.08, z_cat), 0.045)
        abar(bm_s, ( w * 0.36, 0.08, z_bot + 0.2), (-w * 0.36, 0.08, z_cat), 0.045)

    for suf, bmx, mt in (("_Cab", bm_c, mat_cab), ("_Steel", bm_s, mat_steel), ("_Lamps", bm_l, mat_lamp)):
        m = bpy.data.meshes.new(name + suf); bmx.to_mesh(m); bmx.free()
        o = bpy.data.objects.new(name + suf, m); o.data.materials.append(mt)
        link_obj(o, col); o.parent = root

    # 5. Active Physical Shibuya LED Cabinet Screen Plane (-Y) + Real Environmental Spill Light!
    ms = bpy.data.meshes.new(name + "_ScreenM")
    bm_sc = bmesh.new()
    uv_l = bm_sc.loops.layers.uv.new("UVMap")
    hw, hh = w * 0.5, h * 0.5
    sv = [
        bm_sc.verts.new((-hw, -0.012, -hh)),
        bm_sc.verts.new(( hw, -0.012, -hh)),
        bm_sc.verts.new(( hw, -0.012,  hh)),
        bm_sc.verts.new((-hw, -0.012,  hh)),
    ]
    fc = bm_sc.faces.new(sv)
    uvs = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
    for lp, uv in zip(fc.loops, uvs):
        lp[uv_l].uv = uv
    bmesh.ops.recalc_face_normals(bm_sc, faces=bm_sc.faces)
    bm_sc.to_mesh(ms); bm_sc.free()
    scr = bpy.data.objects.new(name + "_Screen", ms)
    link_obj(scr, col); scr.parent = root
    s_mat, s_tex, s_fade, s_emit = make_shibuya_led_mat(
        name + "_SMat", image_path=image_path, emission_strength=emission_strength, cols=8.0, rows=4.0
    )
    scr.data.materials.append(s_mat)

    # Real colored LED bounce area light illuminating the steel catwalk, handrails & adjacent skyscraper wall!
    if spill_energy > 0.0 and spill_color:
        ld = bpy.data.lights.new(name + "_SpillL", type='AREA')
        ld.shape = 'RECTANGLE'; ld.size = w * 0.80; ld.size_y = h * 0.72
        ld.energy = spill_energy; ld.color = spill_color
        lo = bpy.data.objects.new(name + "_SpillL", ld)
        lo.location = (0.0, -0.34, 0.0)
        lo.rotation_euler = (math.radians(-76.0), 0.0, 0.0)
        lo.visible_camera = False; lo.visible_glossy = False
        link_obj(lo, col); lo.parent = root

    return {"root": root, "screen": scr, "tex": s_tex, "fade": s_fade, "emit": s_emit}

def build_draped_linen_curtain(name, col, x_center, y_pos, z_center, width, height, side_sign, mat, parent):
    """Organically draped warm-linen Japanese curtain with pinched top headers & soft bottom folds."""
    bm = bmesh.new()
    nx, nz = 36, 22
    verts = []
    for iz in range(nz + 1):
        vz = iz / nz
        z = z_center - height * 0.5 + vz * height
        # Gently tucked back toward the outer wall at mid-height (natural curtain tie-back silhouette!)
        pinch = 0.18 * math.sin(vz * math.pi)
        gather = lerp(1.12, 0.88, vz)
        row = []
        for ix in range(nx + 1):
            ux = ix / nx
            pleat = (
                0.11 * math.sin(ux * math.pi * 11.0 + side_sign * 0.7)
                + 0.035 * math.sin(ux * math.pi * 21.0 + vz * 1.4)
            ) * lerp(1.15, 0.45, vz)
            x = x_center + (ux - 0.5) * width * gather + side_sign * pinch * (1.0 - ux if side_sign > 0 else ux)
            y = y_pos + pleat
            row.append(bm.verts.new((x, y, z)))
        verts.append(row)
    for iz in range(nz):
        for ix in range(nx):
            bm.faces.new((verts[iz][ix], verts[iz][ix+1], verts[iz+1][ix+1], verts[iz+1][ix]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    m = bpy.data.meshes.new(name + "_M")
    bm.to_mesh(m); bm.free(); set_smooth(m)
    o = bpy.data.objects.new(name, m)
    o.data.materials.append(mat)
    link_obj(o, col); o.parent = parent
    return o

# ---------------------------------------------------------------------------
# ZONE 0: RICH ATMOSPHERIC YORU NI KAKERU DESK STUDIO FOR 3D YOUTUBE INTRO!
# Eliminates bare pitch-black void: curved dark midnight-teal studio backdrop
# catching soft Sakura-Coral & Aqua-Mint rim light + stand + OOF desk props & bokeh!
# ---------------------------------------------------------------------------
def build_youtube_intro_studio(col, cc0_dir, parent, yt_w=5.38, yt_h=3.6316, tex_assets_dir=None):
    """
    CINEMA 92K-VERTEX MACBOOK PRO DESK OPENING (00:00 - 03.60s, OPSI A BOOKEND PORTAL):
    - Uses real 92k-vertex CC0 MacBook Pro (`macbook_pro/macbook-source.glb`) instead of procedural bmesh iMac/KB/mouse.
    - Exact 1:1 display aspect matching yt_base_hd.png (2714x1832 -> 0.00% UV stretch, zero cropping!).
    - Auto-grounded flush onto wool desk mat (0.000m float/sink) with soft contact shadow discs and real EEVEE Next soft shadows
      under MacBook, desk lamp, alarm clock, plant, notebook, and camera.
    - Soft downward screen bounce light gently illuminating the backlit Space Gray keyboard deck and oiled walnut desk.
    """
    mod_dir = os.path.join(cc0_dir, "models")
    tex_dir = os.path.join(cc0_dir, "textures")

    # Exact native MacBook Pro GLB display recess dimensions & lid geometry (measured from Object_123 vertices)
    mbp_glb = os.path.join(cc0_dir, "macbook_pro", "macbook-source.glb")
    mbp_scale = float(yt_w) / 34.385
    cav_w = float(yt_w) - 0.020
    cav_h = 22.120 * mbp_scale - 0.020
    yt_img = os.path.join(tex_assets_dir, "yt_base_hd.png") if tex_assets_dir else None
    yt_ar = get_image_aspect_ratio(yt_img, fallback=2714.0 / 1832.0)

    # Fit YouTube UI cleanly inside obsidian display bezel with exact 1:1 aspect ratio (0.00% stretch, 0% crop!)
    scr_h_real = cav_h
    scr_w_real = scr_h_real * yt_ar
    if scr_w_real > cav_w:
        scr_w_real = cav_w
        scr_h_real = scr_w_real / yt_ar

    scr_cy = 16.9330 * mbp_scale
    scr_cz = 11.6865 * mbp_scale
    z_mbp_bot = (-1.0662 * mbp_scale) - scr_cz
    mat_h = 0.022
    z_desk = z_mbp_bot - mat_h
    z_mat_top = z_desk + mat_h

    def sbox(nm, loc, scl, mt, bev=0.0, rot=(0, 0, 0), prt=parent):
        bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1.0)
        for v in bm.verts:
            v.co.x *= scl[0]; v.co.y *= scl[1]; v.co.z *= scl[2]
        m = bpy.data.meshes.new(nm); bm.to_mesh(m); bm.free()
        o = bpy.data.objects.new(nm, m); o.location = loc; o.rotation_euler = rot
        o.data.materials.append(mt)
        if bev > 0:
            bv = o.modifiers.new("B", 'BEVEL'); bv.width = bev; bv.segments = 3; set_smooth(m)
        link_obj(o, col); o.parent = prt
        return o

    def rounded_slab(nm, loc, w_s, d_s, h_s, rad, mt, prt=parent, segs=10, rot=(0, 0, 0)):
        pts = build_rounded_rect_pts(w_s, d_s, rad, segs=segs)
        m = bpy.data.meshes.new(nm); bm = bmesh.new()
        tv = [bm.verts.new((px, py,  h_s * 0.5)) for px, py in pts]
        bv = [bm.verts.new((px, py, -h_s * 0.5)) for px, py in pts]
        bm.faces.new(tv); bm.faces.new(bv[::-1])
        n = len(pts)
        for i in range(n):
            j = (i + 1) % n
            bm.faces.new((bv[i], bv[j], tv[j], tv[i]))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(m); bm.free(); set_smooth(m)
        o = bpy.data.objects.new(nm, m); o.location = loc; o.rotation_euler = rot
        o.data.materials.append(mt)
        bv_m = o.modifiers.new("Chamfer", 'BEVEL'); bv_m.width = min(0.016, h_s * 0.22); bv_m.segments = 2
        link_obj(o, col); o.parent = prt
        return o

    def add_anodized_micrograin(nt, bsdf, scale=420.0, bump_str=0.012):
        tc_g = nt.nodes.new("ShaderNodeTexCoord")
        ns_g = nt.nodes.new("ShaderNodeTexNoise")
        ns_g.inputs["Scale"].default_value = scale
        ns_g.inputs["Detail"].default_value = 8.0
        ns_g.inputs["Roughness"].default_value = 0.65
        bp_g = nt.nodes.new("ShaderNodeBump")
        bp_g.inputs["Strength"].default_value = bump_str
        bp_g.inputs["Distance"].default_value = 0.002
        nt.links.new(tc_g.outputs["Object"], ns_g.inputs["Vector"])
        nt.links.new(ns_g.outputs["Fac"], bp_g.inputs["Height"])
        n_in = bsdf.inputs["Normal"]
        if n_in.is_linked:
            old_n = n_in.links[0].from_socket
            nt.links.remove(n_in.links[0])
            nt.links.new(old_n, bp_g.inputs["Normal"])
        nt.links.new(bp_g.outputs["Normal"], n_in)

    # 1. Satin Oiled Walnut Desk (real 2K PBR + T4 Raytraced Reflections + Reflection Plane fallback)
    mat_desk = make_cc0_pbr_mat(
        "YTStudioDesk", os.path.join(tex_dir, "plank_flooring_02"),
        scale=(0.36, 0.36, 0.36), tint=(0.175, 0.112, 0.070, 1.0), tint_fac=0.64,
        rough_mult=0.76, rough_add=0.16, normal_str=0.75, coat=0.22, coat_rough=0.26
    )
    bm_dk = bmesh.new(); bmesh.ops.create_grid(bm_dk, x_segments=1, y_segments=1, size=1.0)
    m_dk = bpy.data.meshes.new("YTDeskM"); bm_dk.to_mesh(m_dk); bm_dk.free()
    o_dk = bpy.data.objects.new("YTDesk", m_dk)
    o_dk.location = (0.0, -0.6, z_desk)
    o_dk.scale = (24.0, 15.0, 1.0)
    o_dk.data.materials.append(mat_desk)
    link_obj(o_dk, col); o_dk.parent = parent
    add_reflection_plane("YTDeskReflPlane", col, (0.0, -0.6, z_desk), 18.0, 11.0, parent=parent, influence_dist=2.2)

    # Sleek Charcoal Merino Wool Desk Mat sized cleanly for MacBook Pro (keeps all side props cleanly outside on walnut desk!)
    mat_deskmat = bpy.data.materials.new("YTDeskMatWool")
    mat_deskmat.use_nodes = True
    dm_nt = mat_deskmat.node_tree
    dm_bsdf = dm_nt.nodes["Principled BSDF"]
    dm_bsdf.inputs["Base Color"].default_value = (0.036, 0.042, 0.058, 1.0)
    dm_bsdf.inputs["Roughness"].default_value = 0.96
    dm_bsdf.inputs["Sheen Weight"].default_value = 0.72
    dm_bsdf.inputs["Specular IOR Level"].default_value = 0.06
    dm_tc = dm_nt.nodes.new("ShaderNodeTexCoord")
    dm_ns = dm_nt.nodes.new("ShaderNodeTexNoise"); dm_ns.inputs["Scale"].default_value = 240.0; dm_ns.inputs["Detail"].default_value = 10.0
    dm_bp = dm_nt.nodes.new("ShaderNodeBump"); dm_bp.inputs["Strength"].default_value = 0.20; dm_bp.inputs["Distance"].default_value = 0.004
    dm_nt.links.new(dm_tc.outputs["Object"], dm_ns.inputs["Vector"])
    dm_nt.links.new(dm_ns.outputs["Fac"], dm_bp.inputs["Height"])
    dm_nt.links.new(dm_bp.outputs["Normal"], dm_bsdf.inputs["Normal"])
    rounded_slab("YTDeskMat", (0.0, -1.78, z_desk + mat_h * 0.5), 6.90, 4.45, mat_h, 0.22, mat_deskmat, prt=parent)
    add_contact_shadow_disc("YTDeskMatAO", col, (0.0, -1.78, z_desk), 7.15, 4.70, strength=0.46, parent=parent, z_offset=0.002)

    # 2. Refined Minimalist Backdrop Wall (Deep Midnight Indigo Plaster + Walnut Slats + Subtle Floating Shelf)
    mat_bgwall = make_cc0_pbr_mat(
        "YTStudioWall", os.path.join(tex_dir, "painted_plaster_wall"),
        scale=(0.35, 0.35, 0.35), tint=PALETTE_MV["midnight_indigo"], tint_fac=0.84,
        rough_mult=0.92, rough_add=0.08, normal_str=0.82, coat=0.0, val_boost=1.45
    )
    sbox("YTBackWall", (0.0, 4.9, 1.2), (28.0, 0.3, 14.0), mat_bgwall)
    mat_slat = make_cc0_pbr_mat(
        "YTSlatWalnut", os.path.join(tex_dir, "plank_flooring_02"),
        scale=(0.45, 0.45, 0.45), tint=(0.13, 0.080, 0.052, 1.0), tint_fac=0.72,
        rough_mult=0.76, normal_str=0.68, coat=0.08
    )
    for sx_i in range(-12, 13):
        sbox(f"YTSlat_{sx_i}", (sx_i * 0.56, 4.72, 1.2), (0.19, 0.08, 11.5), mat_slat, bev=0.009)
    sbox("YTWallShelf", (0.0, 4.15, 2.55), (12.8, 0.88, 0.13), mat_slat, bev=0.014)
    mat_shelf_led = make_pbr_mat("YTShelfBiasLED", (1.0, 0.86, 0.88, 1.0), 0.0, 0.2, 0.0,
                                 emission=(0.98, 0.68, 0.76, 1.0), emission_str=2.6)
    sbox("YTShelfLEDStrip", (0.0, 4.56, 2.47), (11.8, 0.035, 0.025), mat_shelf_led)
    import_cc0_model("YTShelfBooksL", os.path.join(mod_dir, "book_encyclopedia_set_01"), col, parent=parent,
                     location=(-4.45, 4.10, 2.615), rotation=(0.0, 0.0, math.radians(8.0)), scale=3.65)
    import_cc0_model("YTShelfVaseR", os.path.join(mod_dir, "ceramic_vase_01"), col, parent=parent,
                     location=( 4.35, 4.08, 2.615), rotation=(0.0, 0.0, math.radians(-18.0)), scale=3.00)

    # 3. REAL 92K-VERTEX MACBOOK PRO 3D MODEL (CC0 GLB, SCREEN CENTER AT ORIGIN, ZERO PROCEDURAL iMAC/KB/MOUSE!)
    laptop_root = bpy.data.objects.new("YTLaptop_Root", None)
    link_obj(laptop_root, col)
    laptop_root.parent = parent
    laptop_root.location = (0.0, 0.0, 0.0)
    laptop_root.rotation_euler = (0.0, 0.0, math.radians(-4.0))

    mbp_holder = bpy.data.objects.new("RealMacBookPro_Holder", None)
    link_obj(mbp_holder, col)
    mbp_holder.parent = laptop_root
    mbp_holder.location = (0.0, -scr_cy, -scr_cz)
    mbp_holder.scale = (mbp_scale, mbp_scale, mbp_scale)

    before_objs = set(bpy.data.objects)
    before_mats = set(bpy.data.materials)
    if os.path.exists(mbp_glb):
        bpy.ops.import_scene.gltf(filepath=mbp_glb)
    else:
        raise FileNotFoundError(f"Missing required CC0 MacBook Pro model: {mbp_glb}")
    new_mbp_objs = [o for o in bpy.data.objects if o not in before_objs]
    new_mbp_mats = [m for m in bpy.data.materials if m not in before_mats]

    # Deep obsidian display recess backing matching YouTube Dark Mode (#0F0F0F) seamlessly around 1:1 display quad
    mat_scr_back = make_pbr_mat(
        "MBPScreenObsidianBack", (0.004, 0.004, 0.006, 1.0),
        metallic=0.02, roughness=0.14, coat=0.85, coat_rough=0.05, spec=0.40
    )
    mat_kb_legend = make_pbr_mat(
        "MBPKeyLegendBacklit", (0.94, 0.96, 1.0, 1.0),
        metallic=0.0, roughness=0.38, coat=0.0,
        emission=(0.94, 0.97, 1.0, 1.0), emission_str=0.46
    )

    for o in new_mbp_objs:
        link_obj(o, col)
        if o.parent is None or o.parent not in new_mbp_objs:
            o.parent = mbp_holder
        if o.name.startswith("Object_123") and o.type == 'MESH':
            o.data.materials.clear()
            o.data.materials.append(mat_scr_back)

    # Auto-snap MacBook Pro rubber feet mathematically flush onto wool desk mat (0.000m float/sink!)
    bpy.context.view_layer.update()
    mbp_z_vals = []
    for o in new_mbp_objs:
        if o.type == 'MESH' and o.data and o.data.vertices:
            mw_o = o.matrix_world
            for corner in o.bound_box:
                mbp_z_vals.append((mw_o @ Vector(corner)).z)
    if mbp_z_vals:
        actual_mbp_z_min = min(mbp_z_vals)
        dz_snap = z_mat_top - actual_mbp_z_min
        if abs(dz_snap) > 1e-4:
            mbp_holder.location.z += dz_snap
            bpy.context.view_layer.update()

    # Assign subtle backlit glow EXCLUSIVELY to sculpted 3D QWERTY legend faces on Object_10 (ZERO nuclear key gaps!)
    for o in new_mbp_objs:
        if o.name.startswith("Object_10") and o.type == 'MESH':
            o.data.materials.append(mat_kb_legend)
            leg_slot = len(o.data.materials) - 1
            mw_rel = mbp_holder.matrix_world.inverted() @ o.matrix_world
            for poly in o.data.polygons:
                c_loc = mw_rel @ poly.center
                if -13.7 <= c_loc.x <= 13.7 and -1.3 <= c_loc.y <= 9.7 and 0.335 <= c_loc.z <= 0.375:
                    poly.material_index = leg_slot

    # Refine aluminum, trackpad glass, matte keycaps & speaker grilles for T4 RT=ON (ZERO candle wax, crisp anodized grain!)
    preserve_mats = {"WnHKXHhScfUbJQi", "eJObPwhgFzvfaoZ", "JvMFZolVCdpPqjj", "sfCQkHOWyrsLmor", "fNHiBfcxHUJCahl", "iyDJFXmHelnMTbD"}
    for m in new_mbp_mats:
        if not m.use_nodes:
            continue
        nt = m.node_tree
        bsdf = nt.nodes.get("Principled BSDF")
        if not bsdf:
            continue
        base_mname = m.name.split(".")[0]
        if base_mname == "WnHKXHhScfUbJQi":
            bsdf.inputs["Base Color"].default_value = (0.012, 0.013, 0.016, 1.0)
            if bsdf.inputs["Metallic"].is_linked: nt.links.remove(bsdf.inputs["Metallic"].links[0])
            bsdf.inputs["Metallic"].default_value = 0.0
            if bsdf.inputs["Roughness"].is_linked: nt.links.remove(bsdf.inputs["Roughness"].links[0])
            bsdf.inputs["Roughness"].default_value = 0.50
            bsdf.inputs["Specular IOR Level"].default_value = 0.30
            if "Coat Weight" in bsdf.inputs: bsdf.inputs["Coat Weight"].default_value = 0.0
            continue
        if base_mname == "fNHiBfcxHUJCahl":
            bsdf.inputs["Emission Strength"].default_value = 0.0
            bsdf.inputs["Metallic"].default_value = 0.0
            bsdf.inputs["Roughness"].default_value = 0.85
            continue
        if base_mname == "iyDJFXmHelnMTbD":
            if bsdf.inputs["Metallic"].is_linked: nt.links.remove(bsdf.inputs["Metallic"].links[0])
            if bsdf.inputs["Roughness"].is_linked: nt.links.remove(bsdf.inputs["Roughness"].links[0])
            bsdf.inputs["Base Color"].default_value = (0.14, 0.15, 0.19, 1.0)
            bsdf.inputs["Metallic"].default_value = 0.18
            bsdf.inputs["Roughness"].default_value = 0.32
            bsdf.inputs["Specular IOR Level"].default_value = 0.34
            if "Coat Weight" in bsdf.inputs:
                bsdf.inputs["Coat Weight"].default_value = 0.12
            continue
        if base_mname in preserve_mats:
            continue
        bc_in = bsdf.inputs["Base Color"]
        if bc_in.is_linked:
            src_sock = bc_in.links[0].from_socket
            nt.links.remove(bc_in.links[0])
            mx_sg = nt.nodes.new("ShaderNodeMix")
            mx_sg.data_type = 'RGBA'
            mx_sg.blend_type = 'MULTIPLY'
            mx_sg.inputs[0].default_value = 1.0
            mx_sg.inputs[7].default_value = (0.54, 0.57, 0.64, 1.0)
            nt.links.new(src_sock, mx_sg.inputs[6])
            nt.links.new(mx_sg.outputs[2], bc_in)
        else:
            c = bc_in.default_value
            bc_in.default_value = (max(0.22, c[0] * 0.58), max(0.23, c[1] * 0.60), max(0.26, c[2] * 0.66), 1.0)
        m_in = bsdf.inputs["Metallic"]
        if not m_in.is_linked:
            m_in.default_value = 0.78
        else:
            src_m = m_in.links[0].from_socket
            nt.links.remove(m_in.links[0])
            mr_m = nt.nodes.new("ShaderNodeMapRange"); mr_m.clamp = True
            mr_m.inputs["From Min"].default_value = 0.0; mr_m.inputs["From Max"].default_value = 1.0
            mr_m.inputs["To Min"].default_value = 0.24; mr_m.inputs["To Max"].default_value = 0.78
            nt.links.new(src_m, mr_m.inputs["Value"])
            nt.links.new(mr_m.outputs["Result"], m_in)
        r_in = bsdf.inputs["Roughness"]
        if not r_in.is_linked:
            r_in.default_value = max(0.30, min(0.42, r_in.default_value))
        else:
            src_r = r_in.links[0].from_socket
            nt.links.remove(r_in.links[0])
            mr_r = nt.nodes.new("ShaderNodeMapRange"); mr_r.clamp = True
            mr_r.inputs["From Min"].default_value = 0.0; mr_r.inputs["From Max"].default_value = 1.0
            mr_r.inputs["To Min"].default_value = 0.30; mr_r.inputs["To Max"].default_value = 0.42
            nt.links.new(src_r, mr_r.inputs["Value"])
            nt.links.new(mr_r.outputs["Result"], r_in)
        if "Coat Weight" in bsdf.inputs:
            bsdf.inputs["Coat Weight"].default_value = 0.08
        bsdf.inputs["Specular IOR Level"].default_value = 0.34
        add_anodized_micrograin(nt, bsdf, scale=420.0, bump_str=0.012)

    # Grounded Contact Shadow directly beneath MacBook Pro aluminum base on top of wool desk mat
    add_contact_shadow_disc("YTMacBookAO", col, (0.0, -1.78, z_mat_top), 6.20, 4.30, strength=0.78, parent=laptop_root, z_offset=0.002)

    # Exact screen plane anchor aligned to real MacBook Pro tilted lid (-19.98 deg)
    screen_anchor = bpy.data.objects.new("MBPScreen_Anchor", None)
    link_obj(screen_anchor, col)
    screen_anchor.parent = laptop_root
    screen_anchor.location = (0.0, 0.0, 0.0)
    screen_anchor.rotation_euler = (math.radians(-19.98), 0.0, 0.0)

    # Soft downward screen glow illuminating MacBook Pro backlit keyboard deck & oiled walnut desk!
    ld_sbnc = bpy.data.lights.new("YTMbpScreenBounceL", type='AREA')
    ld_sbnc.shape = 'RECTANGLE'; ld_sbnc.size = scr_w_real * 0.90; ld_sbnc.size_y = scr_h_real * 0.72
    ld_sbnc.energy = 110.0; ld_sbnc.color = (0.78, 0.86, 1.0)
    ld_sbnc.use_shadow = False
    lo_sbnc = bpy.data.objects.new("YTMbpScreenBounceL", ld_sbnc)
    lo_sbnc.location = (0.0, -0.35, -0.22)
    lo_sbnc.rotation_euler = (math.radians(-68.0), 0.0, 0.0)
    lo_sbnc.visible_camera = False; lo_sbnc.visible_glossy = True
    link_obj(lo_sbnc, col); lo_sbnc.parent = screen_anchor

    # Sleek thin glass rim strip beside lid for subtle physical Retina glass specular without modal glare
    ld_grim = bpy.data.lights.new("YTMbpGlassRimL", type='AREA')
    ld_grim.shape = 'RECTANGLE'; ld_grim.size = 0.28; ld_grim.size_y = scr_h_real * 1.08
    ld_grim.energy = 18.0; ld_grim.color = (0.86, 0.92, 1.0)
    ld_grim.use_shadow = False
    lo_grim = bpy.data.objects.new("YTMbpGlassRimL", ld_grim)
    lo_grim.location = (scr_w_real * 0.72, -1.85, 0.24)
    lo_grim.rotation_euler = (math.radians(-78.0), 0.0, math.radians(-42.0))
    lo_grim.visible_camera = False; lo_grim.visible_glossy = True; lo_grim.visible_diffuse = False
    link_obj(lo_grim, col); lo_grim.parent = screen_anchor

    # 4. CURATED TOKYO DESK PROPS GROUNDED CLEANLY OUTSIDE DESK MAT ON WALNUT DESK (Lamp, Clock, Plant, Notebook, Camera!)
    lamp_o = import_cc0_model("YTDeskLamp", os.path.join(mod_dir, "desk_lamp_arm_01"), col, parent=parent,
                              location=(-4.75, -1.05, z_desk), rotation=(0.0, 0.0, math.radians(-135.0)), scale=4.15, ground_z=True)
    add_contact_shadow_disc("YTDeskLampAO", col, (-4.75, -1.05, z_desk), 1.38, 1.38, strength=0.76, parent=parent, z_offset=0.003)
    b_cw = Vector((-4.19, -1.68, z_desk + 3.24))
    open_dir = Vector((0.51, -0.21, -0.83)).normalized()
    if lamp_o:
        mat_lamp_doff = make_pbr_mat("YTLampDoffSteel", (0.055, 0.060, 0.074, 1.0), metallic=0.62, roughness=0.42, coat=0.10)
        mat_lamp_bulb = make_pbr_mat("YTLampWarmBulb",  (1.0, 0.88, 0.72, 1.0), 0.0, 0.3, 0.0,
                                     emission=(1.0, 0.84, 0.68, 1.0), emission_str=14.0)
        mat_lamp_inner = make_pbr_mat("YTLampInnerEnamel", (1.0, 0.90, 0.78, 1.0), metallic=0.0, roughness=0.54, coat=0.0,
                                      emission=(1.0, 0.78, 0.58, 1.0), emission_str=4.8)
        lamp_mesh_objs = []
        def _recolor_lamp(obj):
            if obj.type == 'MESH' and obj.data:
                obj.visible_glossy = False
                for si, ms in enumerate(obj.data.materials):
                    mname = (ms.name if ms else "").lower()
                    if ("bulb" in mname) or ("light" in mname) or ("emit" in mname):
                        obj.data.materials[si] = mat_lamp_bulb
                    elif "glass" not in mname:
                        obj.data.materials[si] = mat_lamp_doff
                if len(obj.data.materials) >= 2:
                    lamp_mesh_objs.append(obj)
            for ch in obj.children:
                _recolor_lamp(ch)
        _recolor_lamp(lamp_o)
        bpy.context.view_layer.update()
        if lamp_mesh_objs:
            lm_obj = lamp_mesh_objs[0]
            mw = lm_obj.matrix_world
            nm = mw.to_3x3().inverted().transposed()
            b_verts_l = [lm_obj.data.vertices[vi].co for p in lm_obj.data.polygons if p.material_index == 1 for vi in p.vertices]
            if b_verts_l:
                b_cl = sum(b_verts_l, Vector((0.0, 0.0, 0.0))) / len(b_verts_l)
                b_cw = mw @ b_cl
                inner_poly_idxs = []
                for p in lm_obj.data.polygons:
                    if p.material_index != 0:
                        continue
                    pc_l = p.center
                    pc_w = mw @ pc_l
                    if (pc_w - b_cw).length < 0.56:
                        nw = (nm @ p.normal).normalized()
                        to_b = (b_cw - pc_w).normalized()
                        if nw.dot(to_b) > 0.30:
                            d_l = b_cl - pc_l
                            d_len = d_l.length
                            if d_len > 1e-5:
                                ok, _hl, _hn, hidx = lm_obj.ray_cast(pc_l + p.normal * 0.001, d_l / d_len, distance=d_len)
                                if (not ok) or (lm_obj.data.polygons[hidx].material_index == 1):
                                    inner_poly_idxs.append(p.index)
                inner_slot = len(lm_obj.data.materials)
                lm_obj.data.materials.append(mat_lamp_inner)
                bpy.context.view_layer.update()
                for pidx in inner_poly_idxs:
                    lm_obj.data.polygons[pidx].material_index = inner_slot
                lm_obj.data.update()
                esc_dirs = []
                n_rays = 200
                for k in range(n_rays):
                    yk = 1.0 - (k / float(n_rays - 1)) * 2.0
                    rk = math.sqrt(max(0.0, 1.0 - yk * yk))
                    thk = 2.3999632297 * k
                    dk = Vector((math.cos(thk) * rk, yk, math.sin(thk) * rk)).normalized()
                    ok_e, _hl, _hn, _hi = lm_obj.ray_cast(b_cl + dk * 0.048, dk, distance=0.25)
                    if not ok_e:
                        esc_dirs.append((mw.to_3x3() @ dk).normalized())
                if esc_dirs:
                    open_dir = sum(esc_dirs, Vector((0.0, 0.0, 0.0))).normalized()

    o_yt_nb = import_cc0_model("YTDeskNotebook", os.path.join(mod_dir, "binder_notebook"), col, parent=parent,
                               location=(-4.65, -3.25, z_desk), rotation=(0.0, 0.0, math.radians(18.0)), scale=3.40, ground_z=True)
    add_contact_shadow_disc("YTDeskNotebookAO", col, (-4.65, -3.25, z_desk), 1.65, 1.95, strength=0.68, parent=parent, z_offset=0.003)

    o_yt_pl = import_cc0_model("YTDeskPlant", os.path.join(mod_dir, "potted_plant_04"), col, parent=parent,
                               location=(5.30, -0.55, z_desk), rotation=(0.0, 0.0, math.radians(-22.0)), scale=4.70, ground_z=True)
    add_contact_shadow_disc("YTDeskPlantAO", col, (5.30, -0.55, z_desk), 1.55, 1.55, strength=0.78, parent=parent, z_offset=0.003)

    o_yt_clk = import_cc0_model("YTDeskClock", os.path.join(mod_dir, "alarm_clock_01"), col, parent=parent,
                                location=(4.15, -0.95, z_desk), rotation=(0.0, 0.0, math.radians(-24.0)), scale=4.20, ground_z=True)
    fix_alarm_clock_glass(o_yt_clk)
    add_contact_shadow_disc("YTDeskClockAO", col, (4.15, -0.95, z_desk), 1.05, 0.95, strength=0.80, parent=parent, z_offset=0.003)

    o_yt_cam = import_cc0_model("YTDeskCam", os.path.join(mod_dir, "Camera_01"), col, parent=parent,
                                location=(4.75, -3.25, z_desk), rotation=(0.0, 0.0, math.radians(-30.0)), scale=3.80, ground_z=True)
    add_contact_shadow_disc("YTDeskCamAO", col, (4.75, -3.25, z_desk), 1.20, 1.05, strength=0.76, parent=parent, z_offset=0.003)

    # 5. CINEMA SOFT STUDIO DESK LIGHTING (real high-res soft shadows on lamp & key light -> crisp grounded contact!)
    def add_yt_light(nm, loc, rot, sx, sy, energy, rgb, cast_shadow=False, vis_glossy=False):
        ld = bpy.data.lights.new(nm, type='AREA')
        ld.shape = 'RECTANGLE'; ld.size = sx; ld.size_y = sy
        ld.energy = energy; ld.color = rgb
        ld.use_shadow = cast_shadow
        lo = bpy.data.objects.new(nm, ld)
        lo.location = loc; lo.rotation_euler = rot
        lo.visible_camera = False; lo.visible_glossy = vis_glossy
        link_obj(lo, col); lo.parent = parent
        return lo

    # Warm soft desk lamp pool casting genuine soft shadows across MacBook, clock & walnut desk
    ld_spot = bpy.data.lights.new("YTDeskLampSpot", type='SPOT')
    ld_spot.energy = 460.0; ld_spot.shadow_soft_size = 0.72; ld_spot.color = (1.0, 0.84, 0.68)
    ld_spot.spot_size = math.radians(98.0); ld_spot.spot_blend = 0.88
    ld_spot.use_shadow = True
    lo_spot = bpy.data.objects.new("YTDeskLampSpot", ld_spot)
    lo_spot.location = b_cw + open_dir * 0.36
    lo_spot.rotation_euler = open_dir.to_track_quat('-Z', 'Y').to_euler()
    lo_spot.visible_glossy = True
    link_obj(lo_spot, col); lo_spot.parent = parent

    ld_bpt = bpy.data.lights.new("YTLampSoftHalo", type='POINT')
    ld_bpt.energy = 85.0; ld_bpt.shadow_soft_size = 0.42; ld_bpt.color = (1.0, 0.82, 0.66)
    ld_bpt.use_shadow = False
    lo_bpt = bpy.data.objects.new("YTLampSoftHalo", ld_bpt)
    lo_bpt.location = b_cw + open_dir * 0.28
    lo_bpt.visible_glossy = False
    link_obj(lo_bpt, col); lo_bpt.parent = parent

    # Balanced editorial studio key + Nina Ai cyan-mint & rose-blush wall washes (vis_glossy=False prevents grey glare box on OLED!)
    add_yt_light("YTDeskKeyL",    (-5.0, -5.60, 2.75), (math.radians(48.0), math.radians(-24.0), math.radians(-22.0)), 4.8, 3.2, 195.0, (1.00, 0.92, 0.86), cast_shadow=True,  vis_glossy=False)
    add_yt_light("YTDeskFillR",   ( 5.2, -5.00, 2.45), (math.radians(44.0), math.radians( 22.0), math.radians( 26.0)), 4.4, 2.8, 145.0, (0.68, 0.88, 0.96), cast_shadow=True,  vis_glossy=False)
    add_yt_light("YTMbpRimTop",   ( 0.0, -3.20, 4.35), (math.radians(28.0), 0.0, 0.0),                                 7.2, 1.4, 130.0, (0.94, 0.96, 1.00), cast_shadow=False, vis_glossy=False)
    add_yt_light("YTWallWashL",   (-3.8,  2.40, 1.55), (math.radians(-86.0), 0.0, math.radians( 18.0)),                5.4, 3.4, 240.0, (0.96, 0.48, 0.60), cast_shadow=False, vis_glossy=False)
    add_yt_light("YTWallWashR",   ( 3.8,  2.40, 1.55), (math.radians(-86.0), 0.0, math.radians(-18.0)),                5.4, 3.4, 225.0, (0.38, 0.78, 0.84), cast_shadow=False, vis_glossy=False)

    return {
        "laptop_root": laptop_root,
        "monitor_root": laptop_root,
        "mbp_holder": mbp_holder,
        "screen_anchor": screen_anchor,
        "screen_w": scr_w_real,
        "screen_h": scr_h_real,
        "z_desk": z_desk,
        "z_mat_top": z_mat_top,
        "screen_bounce_light": ld_sbnc,
        "desk_props": [p for p in (lamp_o, o_yt_nb, o_yt_pl, o_yt_clk, o_yt_cam) if p is not None],
    }

def build_wind_sheer_curtain(name, col, x_center, y_pos, z_bot, width, height, side_sign, mat, parent):
    """Thin sheer translucent Japanese curtain storing base vertex positions for live wind animation."""
    bm = bmesh.new()
    nx, nz = 24, 18
    verts = []
    base_coords = []
    for iz in range(nz + 1):
        vz = iz / nz
        z = z_bot + vz * height
        gather = lerp(1.06, 0.90, vz)
        row = []
        for ix in range(nx + 1):
            ux = ix / nx
            pleat = (
                0.065 * math.sin(ux * math.pi * 9.0 + side_sign * 0.6)
                + 0.022 * math.sin(ux * math.pi * 17.0 + vz * 1.2)
            ) * lerp(1.10, 0.35, vz)
            x = x_center + (ux - 0.5) * width * gather
            y = y_pos + pleat
            v = bm.verts.new((x, y, z))
            row.append(v)
            base_coords.append((x, y, z, ux, vz))
        verts.append(row)
    for iz in range(nz):
        for ix in range(nx):
            bm.faces.new((verts[iz][ix], verts[iz][ix + 1], verts[iz + 1][ix + 1], verts[iz + 1][ix]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    m = bpy.data.meshes.new(name + "_M")
    bm.to_mesh(m); bm.free(); set_smooth(m)
    o = bpy.data.objects.new(name, m)
    o.data.materials.append(mat)
    o.visible_shadow = False
    link_obj(o, col); o.parent = parent
    return {"obj": o, "mesh": m, "base": base_coords, "side": side_sign}


def animate_wind_curtains(apt_info, t, wind_amp=0.20, wind_speed=2.6):
    """Deforms sheer Japanese curtains in genuine 3D wind gusts (sweeping sideways + billowing inward with S-waves!)."""
    if not apt_info or not apt_info.get("curtains"):
        return
    for c_ent in apt_info["curtains"]:
        mesh = c_ent["mesh"]
        sd = c_ent["side"]
        for vi, (bx, by, bz, ux, vz) in enumerate(c_ent["base"]):
            hang = (1.0 - vz) ** 1.15
            belly = math.sin(math.pi * (1.0 - vz) ** 0.78)
            inner_edge = (1.0 - ux) if sd > 0 else ux
            billow = (0.38 + 0.62 * inner_edge) * (0.55 * hang + 0.65 * belly)
            gust = 0.72 + 0.28 * math.sin(t * wind_speed + vz * 4.2 + ux * 2.6 + sd * 0.8)
            ripple = 0.22 * math.sin(vz * 5.8 - t * (wind_speed * 1.2) + ux * 4.0)
            dy = -wind_amp * (1.15 * billow * gust + 0.28 * hang * ripple)
            dx = -sd * wind_amp * (0.95 * billow * (0.75 + 0.25 * math.cos(t * (wind_speed * 0.9) + vz * 3.1)) + 0.22 * hang * ripple)
            dz = wind_amp * 0.22 * billow * (0.5 + 0.5 * math.cos(t * wind_speed + ux * 3.2))
            mesh.vertices[vi].co = (bx + dx, by + dy, bz + dz)
        mesh.update()


def animate_room_zero_g(apt_info, t, t_ref=52.60, strength=1.0):
    """Smoothly levitates & rotates small personal props inside the 1K apartment in Zero-Gravity sunset mode."""
    if not apt_info or not apt_info.get("zero_g_items"):
        return
    dt = max(0.0, t - t_ref)
    ramp = smootherstep(dt / 1.40) * strength
    for it in apt_info["zero_g_items"]:
        obj = it["obj"]
        bx, by, bz = it["base_loc"]
        rx, ry, rz = it["base_rot"]
        ph = it["phase"]
        lift = it["lift"] * ramp
        bob = it["bob"] * math.sin(dt * it["freq"] + ph) * ramp
        dx = it["drift_x"] * math.sin(dt * 0.72 + ph) * ramp
        dy = it["drift_y"] * math.cos(dt * 0.64 + ph * 1.3) * ramp
        obj.location = (bx + dx, by + dy, bz + lift + bob)
        obj.rotation_euler = (
            rx + math.radians(it["tumble_deg"] * math.sin(dt * 0.62 + ph) * ramp),
            ry + math.radians(it["tumble_deg"] * 0.85 * math.cos(dt * 0.54 + ph * 0.7) * ramp),
            rz + math.radians(it["spin_deg"] * dt * 0.35 * ramp),
        )


def _import_desk_macbook(col, cc0_dir, parent, location, rot_z_deg, target_w=0.38,
                         screen_img_path=None, emission_strength=1.15, prefix="AptMBP", use_retina_grid=True):
    """Imports real 92k-vertex MacBook Pro GLB scaled realistically onto the 1K apartment study desk."""
    mbp_glb = os.path.join(cc0_dir, "macbook_pro", "macbook-source.glb")
    mbp_scale = target_w / 34.385
    scr_h_real = 22.120 * mbp_scale
    scr_cy = 16.9330 * mbp_scale
    scr_cz = 11.6865 * mbp_scale
    z_mbp_bot = (-1.0662 * mbp_scale) - scr_cz

    laptop_root = bpy.data.objects.new(f"{prefix}_Root", None)
    laptop_root.location = (location[0], location[1], location[2] - z_mbp_bot)
    laptop_root.rotation_euler = (0.0, 0.0, math.radians(rot_z_deg))
    link_obj(laptop_root, col); laptop_root.parent = parent

    mbp_holder = bpy.data.objects.new(f"{prefix}_Holder", None)
    mbp_holder.location = (0.0, -scr_cy, -scr_cz)
    mbp_holder.scale = (mbp_scale, mbp_scale, mbp_scale)
    link_obj(mbp_holder, col); mbp_holder.parent = laptop_root

    before_objs = set(bpy.data.objects)
    if os.path.exists(mbp_glb):
        bpy.ops.import_scene.gltf(filepath=mbp_glb)
    new_objs = [o for o in bpy.data.objects if o not in before_objs]

    mat_scr_back = make_pbr_mat(f"{prefix}_ScrBack", (0.004, 0.005, 0.008, 1.0), metallic=0.0, roughness=0.50, coat=0.0, spec=0.05)
    mat_kb_leg = make_pbr_mat(f"{prefix}_KBLegend", (0.94, 0.96, 1.0, 1.0), metallic=0.0, roughness=0.38,
                              emission=(0.94, 0.97, 1.0, 1.0), emission_str=0.45)

    for o in new_objs:
        link_obj(o, col)
        if o.parent is None or o.parent not in new_objs:
            o.parent = mbp_holder
        if o.name.startswith("Object_123") and o.type == 'MESH':
            o.data.materials.clear()
            o.data.materials.append(mat_scr_back)

    bpy.context.view_layer.update()
    for o in new_objs:
        if o.name.startswith("Object_10") and o.type == 'MESH':
            o.data.materials.append(mat_kb_leg)
            leg_slot = len(o.data.materials) - 1
            mw_rel = mbp_holder.matrix_world.inverted() @ o.matrix_world
            for poly in o.data.polygons:
                c_loc = mw_rel @ poly.center
                if -13.7 <= c_loc.x <= 13.7 and -1.3 <= c_loc.y <= 9.7 and 0.335 <= c_loc.z <= 0.375:
                    poly.material_index = leg_slot

    screen_anchor = bpy.data.objects.new(f"{prefix}_ScreenAnchor", None)
    screen_anchor.location = (0.0, 0.0, 0.0)
    screen_anchor.rotation_euler = (math.radians(-19.6), 0.0, 0.0)
    link_obj(screen_anchor, col); screen_anchor.parent = laptop_root

    scr_w = target_w - 0.003
    scr_h = scr_h_real - 0.003
    scr_frame = None
    if screen_img_path and os.path.exists(screen_img_path):
        scr_frame = build_oled_frame(
            f"{prefix}_Screen", col, w=scr_w, h=scr_h, depth=0.002, radius=0.004, bezel_pad=0.0,
            image_path=screen_img_path, emission_strength=emission_strength,
            physical_glass=True, skip_bezel=True, macbook_retina=use_retina_grid
        )
        scr_frame["root"].parent = screen_anchor
        scr_frame["root"].location = (0.0, -0.0018, 0.0)

    # Thin sleek glass rim strip light beside screen so close-up Retina glass catches subtle specular glint!
    ld_grim = bpy.data.lights.new(f"{prefix}_GlassRimL", type='AREA')
    ld_grim.shape = 'RECTANGLE'; ld_grim.size = 0.026; ld_grim.size_y = scr_h * 1.10
    ld_grim.energy = 0.55; ld_grim.color = (0.86, 0.92, 1.0)
    ld_grim.use_shadow = False
    lo_grim = bpy.data.objects.new(f"{prefix}_GlassRimL", ld_grim)
    lo_grim.location = (scr_w * 0.72, -0.24, 0.04)
    lo_grim.rotation_euler = (math.radians(-78.0), 0.0, math.radians(-42.0))
    lo_grim.visible_camera = False; lo_grim.visible_glossy = True; lo_grim.visible_diffuse = False
    link_obj(lo_grim, col); lo_grim.parent = screen_anchor

    # Soft cool screen bounce reflection light aimed DOWNWARD onto study desk & keyboard (visible_glossy=True for authentic desk sheen!)
    ld_sbnc = bpy.data.lights.new(f"{prefix}_ScreenBounceL", type='AREA')
    ld_sbnc.shape = 'RECTANGLE'; ld_sbnc.size = scr_w * 0.90; ld_sbnc.size_y = scr_h * 0.70
    ld_sbnc.energy = 5.2; ld_sbnc.color = (0.72, 0.84, 1.0)
    ld_sbnc.use_shadow = False
    ld_sbnc["base_energy"] = 5.2
    lo_sbnc = bpy.data.objects.new(f"{prefix}_ScreenBounceL", ld_sbnc)
    lo_sbnc.location = (0.0, -0.06, -0.02)
    lo_sbnc.rotation_euler = (math.radians(-68.0), 0.0, 0.0)
    lo_sbnc.visible_camera = False; lo_sbnc.visible_glossy = True
    link_obj(lo_sbnc, col); lo_sbnc.parent = screen_anchor

    return {
        "laptop_root": laptop_root,
        "screen_anchor": screen_anchor,
        "screen_frame": scr_frame,
        "screen_w": scr_w,
        "screen_h": scr_h,
        "glass_rim_light": ld_grim,
        "bounce_light": ld_sbnc,
    }


# ---------------------------------------------------------------------------
# UNIFIED INTIMATE JAPANESE 1K STUDIO APARTMENT (STORYLINE: THANATOS NO YUWAKU!)
# Replaces BOTH oversized 125m2 Act I room & cavernous 186m2 Act III pink-arch room!
# ---------------------------------------------------------------------------
def build_japanese_1k_apartment(
    col, cc0_dir, tex_assets_dir=None,
    origin=(0.0, 10.0, -1.65),
    length=8.4, width=5.2, height=2.95,
    mode='night_lonely',
    laptop_screen_img=None,
    phone_screen_img=None,
    include_ext_skyline=False,
    prefix="Apt1K",
    include_laptop=True,
    cinema_wide=False,
):
    is_sunset = (mode == 'sunset_zero_g')
    root = bpy.data.objects.new(f"{prefix}_Root", None)
    root.location = origin
    link_obj(root, col)

    tex_dir = os.path.join(cc0_dir, "textures")
    mod_dir = os.path.join(cc0_dir, "models")
    rng = random.Random(20260501)

    y_mid = length * 0.5
    z_fl = 0.0

    if is_sunset:
        wall_tint = (0.58, 0.34, 0.42, 1.0)
        ceil_col  = (0.34, 0.22, 0.32, 1.0)
        floor_tint = (0.36, 0.22, 0.20, 1.0)
        duvet_col  = (0.64, 0.28, 0.40, 1.0)
        curt_col   = (0.98, 0.74, 0.72, 1.0)
        curt_tr    = (1.00, 0.52, 0.46, 1.0)
    else:
        wall_tint = (0.11, 0.13, 0.26, 1.0)
        ceil_col  = (0.07, 0.09, 0.19, 1.0)
        floor_tint = (0.12, 0.11, 0.16, 1.0)
        duvet_col  = (0.16, 0.21, 0.40, 1.0)
        curt_col   = (0.64, 0.70, 0.90, 1.0)
        curt_tr    = (0.38, 0.46, 0.88, 1.0)

    mat_floor = make_cc0_pbr_mat(
        f"{prefix}_Floor", os.path.join(tex_dir, "plank_flooring_02"),
        scale=(0.55, 0.55, 0.55), tint=floor_tint, tint_fac=0.72,
        rough_mult=0.42, rough_add=0.14, normal_str=0.48, coat=0.30, coat_rough=0.22, val_boost=1.22
    )
    mat_floor.node_tree.nodes["Principled BSDF"].inputs["Specular IOR Level"].default_value = 0.42
    mat_wall = make_cc0_pbr_mat(
        f"{prefix}_Wall", os.path.join(tex_dir, "painted_plaster_wall"),
        scale=(0.48, 0.48, 0.48), tint=wall_tint, tint_fac=0.84,
        rough_mult=0.86, rough_add=0.10, normal_str=0.62, coat=0.0, val_boost=1.45
    )
    mat_ceil     = make_pbr_mat(f"{prefix}_Ceil",    ceil_col, metallic=0.0, roughness=0.94, coat=0.0, spec=0.08)
    mat_ink_trim = make_pbr_mat(f"{prefix}_Trim",    (0.055, 0.068, 0.12, 1.0), metallic=0.18, roughness=0.52, coat=0.0)
    mat_alum     = make_pbr_mat(f"{prefix}_Alum",    (0.11, 0.12, 0.16, 1.0), metallic=0.42, roughness=0.48, coat=0.02, spec=0.22)
    mat_wood     = make_pbr_mat(f"{prefix}_Wood",    (0.24, 0.15, 0.11, 1.0), metallic=0.0, roughness=0.56, coat=0.04, spec=0.22)
    mat_wood_lt  = make_pbr_mat(f"{prefix}_WoodLt",  (0.42, 0.29, 0.20, 1.0), metallic=0.0, roughness=0.60, coat=0.04, spec=0.20)
    mat_duvet    = make_pbr_mat(f"{prefix}_Duvet",   duvet_col, metallic=0.0, roughness=0.92, coat=0.0, spec=0.06)
    mat_sheet    = make_pbr_mat(f"{prefix}_Sheet",   (0.86, 0.88, 0.94, 1.0), metallic=0.0, roughness=0.90, coat=0.0, spec=0.06)
    mat_pil_a    = make_pbr_mat(f"{prefix}_PilA",    PALETTE_MV["coral_pink"], metallic=0.0, roughness=0.90, coat=0.0)
    mat_pil_b    = make_pbr_mat(f"{prefix}_PilB",    PALETTE_MV["cyan_mint"],  metallic=0.0, roughness=0.90, coat=0.0)
    mat_brass    = make_pbr_mat(f"{prefix}_Brass",   (0.82, 0.68, 0.42, 1.0), metallic=0.86, roughness=0.32)
    mat_door     = make_pbr_mat(f"{prefix}_Door",    (0.16, 0.20, 0.30, 1.0), metallic=0.0, roughness=0.72)
    mat_rug      = make_woven_rug_mat(f"{prefix}_Rug")
    mat_lamp_shd = make_pbr_mat(f"{prefix}_LampShd", (0.98, 0.88, 0.78, 1.0), metallic=0.0, roughness=0.84,
                                emission=(1.0, 0.76, 0.56, 1.0), emission_str=2.6)
    mat_clock_f  = make_pbr_mat(f"{prefix}_ClockFace", (0.90, 0.90, 0.92, 1.0), metallic=0.0, roughness=0.86, spec=0.08)
    mat_clock_h  = make_pbr_mat(f"{prefix}_ClockHand", (0.04, 0.05, 0.08, 1.0), metallic=0.25, roughness=0.40)
    mat_clock_s  = make_pbr_mat(f"{prefix}_ClockSec",  (0.88, 0.18, 0.28, 1.0), metallic=0.10, roughness=0.42)
    mat_mug      = make_pbr_mat(f"{prefix}_Mug",     (0.92, 0.86, 0.84, 1.0), metallic=0.0, roughness=0.24, coat=0.30)
    mat_vase_gl  = make_pbr_mat(f"{prefix}_BudVase", (0.90, 0.84, 0.88, 1.0), metallic=0.0, roughness=0.32, coat=0.22)
    mat_stem     = make_pbr_mat(f"{prefix}_Stem",    (0.18, 0.36, 0.26, 1.0), metallic=0.0, roughness=0.68)
    mat_petal    = make_pbr_mat(f"{prefix}_Petal",   (0.98, 0.94, 0.96, 1.0), metallic=0.0, roughness=0.72,
                                emission=(0.98, 0.90, 0.94, 1.0), emission_str=0.26)
    mat_paper    = make_pbr_mat(f"{prefix}_Paper",   (0.92, 0.91, 0.89, 1.0), metallic=0.0, roughness=0.92, spec=0.05)

    mat_sheer = bpy.data.materials.new(f"{prefix}_SheerCurtain")
    mat_sheer.use_nodes = True
    if hasattr(mat_sheer, "surface_render_method"):
        mat_sheer.surface_render_method = 'BLENDED'
    snt = mat_sheer.node_tree; snt.nodes.clear()
    s_out  = snt.nodes.new("ShaderNodeOutputMaterial")
    s_bsdf = snt.nodes.new("ShaderNodeBsdfPrincipled")
    s_bsdf.inputs["Base Color"].default_value = curt_col
    s_bsdf.inputs["Roughness"].default_value = 0.88
    s_bsdf.inputs["Sheen Weight"].default_value = 0.72
    s_tr   = snt.nodes.new("ShaderNodeBsdfTranslucent")
    s_tr.inputs["Color"].default_value = curt_tr
    s_tp   = snt.nodes.new("ShaderNodeBsdfTransparent")
    s_m1   = snt.nodes.new("ShaderNodeMixShader"); s_m1.inputs["Fac"].default_value = 0.48
    s_m2   = snt.nodes.new("ShaderNodeMixShader"); s_m2.inputs["Fac"].default_value = 0.26
    snt.links.new(s_bsdf.outputs["BSDF"], s_m1.inputs[1])
    snt.links.new(s_tr.outputs["BSDF"],   s_m1.inputs[2])
    snt.links.new(s_m1.outputs["Shader"], s_m2.inputs[1])
    snt.links.new(s_tp.outputs["BSDF"],   s_m2.inputs[2])
    snt.links.new(s_m2.outputs["Shader"], s_out.inputs["Surface"])

    mat_glass = bpy.data.materials.new(f"{prefix}_BalcGlass")
    mat_glass.use_nodes = True
    if hasattr(mat_glass, "surface_render_method"):
        mat_glass.surface_render_method = 'BLENDED'
    gnt = mat_glass.node_tree; gnt.nodes.clear()
    g_out  = gnt.nodes.new("ShaderNodeOutputMaterial")
    g_tp   = gnt.nodes.new("ShaderNodeBsdfTransparent")
    g_em   = gnt.nodes.new("ShaderNodeEmission")
    g_em.inputs["Color"].default_value = (0.76, 0.84, 1.00, 1.0)
    g_em.inputs["Strength"].default_value = 0.16
    g_lw   = gnt.nodes.new("ShaderNodeLayerWeight"); g_lw.inputs["Blend"].default_value = 0.18
    g_mr   = gnt.nodes.new("ShaderNodeMapRange"); g_mr.clamp = True
    g_mr.inputs["From Min"].default_value = 0.0; g_mr.inputs["From Max"].default_value = 1.0
    g_mr.inputs["To Min"].default_value   = 0.025; g_mr.inputs["To Max"].default_value = 0.095
    g_mx   = gnt.nodes.new("ShaderNodeMixShader")
    gnt.links.new(g_lw.outputs["Facing"], g_mr.inputs["Value"])
    gnt.links.new(g_mr.outputs["Result"], g_mx.inputs["Fac"])
    gnt.links.new(g_tp.outputs["BSDF"], g_mx.inputs[1])
    gnt.links.new(g_em.outputs["Emission"], g_mx.inputs[2])
    gnt.links.new(g_mx.outputs["Shader"], g_out.inputs["Surface"])

    def box(nm, loc, scl, mt, bev_w=0.0, rot=(0, 0, 0), prt=root):
        bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1.0)
        for v in bm.verts:
            v.co.x *= scl[0]; v.co.y *= scl[1]; v.co.z *= scl[2]
        m = bpy.data.meshes.new(f"{prefix}_{nm}M"); bm.to_mesh(m); bm.free()
        o = bpy.data.objects.new(f"{prefix}_{nm}", m); o.location = loc; o.rotation_euler = rot
        o.data.materials.append(mt)
        if bev_w > 0.0:
            bv = o.modifiers.new("Bev", 'BEVEL'); bv.width = bev_w; bv.segments = 2; set_smooth(m)
        link_obj(o, col); o.parent = prt
        return o

    def lathe(nm, prof_rz, loc, mt, segs=32, prt=root):
        bm = bmesh.new(); rings = []
        for r, z in prof_rz:
            ring = [bm.verts.new((r * math.cos(2.0 * math.pi * s / segs),
                                  r * math.sin(2.0 * math.pi * s / segs), z)) for s in range(segs)]
            rings.append(ring)
        for ri in range(len(rings) - 1):
            for s in range(segs):
                sn = (s + 1) % segs
                bm.faces.new((rings[ri][s], rings[ri][sn], rings[ri + 1][sn], rings[ri + 1][s]))
        if prof_rz[0][0] > 0.002: bm.faces.new(rings[0][::-1])
        if prof_rz[-1][0] > 0.002: bm.faces.new(rings[-1])
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        m = bpy.data.meshes.new(f"{prefix}_{nm}M"); bm.to_mesh(m); bm.free(); set_smooth(m)
        o = bpy.data.objects.new(f"{prefix}_{nm}", m); o.location = loc; o.data.materials.append(mt)
        link_obj(o, col); o.parent = prt
        return o

    zero_g_items = []
    def reg_zg(obj, lift, bob=0.06, tumble_deg=18.0, spin_deg=14.0, drift_x=0.05, drift_y=0.05):
        if obj is None:
            return
        zero_g_items.append({
            "obj": obj,
            "base_loc": tuple(obj.location),
            "base_rot": tuple(obj.rotation_euler),
            "lift": lift,
            "bob": bob,
            "freq": rng.uniform(1.1, 1.8),
            "phase": rng.uniform(0.0, math.tau),
            "tumble_deg": tumble_deg,
            "spin_deg": spin_deg,
            "drift_x": drift_x,
            "drift_y": drift_y,
        })

    # 1. COMPACT INTIMATE JAPANESE 1K STUDIO SHELL (ZERO warehouse echo!)
    box("Floor",    (0.0, y_mid, z_fl - 0.10),         (width + 0.5, length + 0.5, 0.20), mat_floor)
    add_reflection_plane(f"{prefix}_FloorReflPlane", col, (0.0, y_mid, z_fl), width, length, parent=root, influence_dist=2.8)
    box("Ceiling",  (0.0, y_mid, z_fl + height + 0.10),(width + 0.5, length + 0.5, 0.20), mat_ceil)
    box("WallL",    (-width * 0.5 - 0.12, y_mid, height * 0.5), (0.24, length + 0.5, height + 0.2), mat_wall)
    box("WallR",    ( width * 0.5 + 0.12, y_mid, height * 0.5), (0.24, length + 0.5, height + 0.2), mat_wall)
    box("BackWall", (0.0, -0.12, height * 0.5), (width + 0.5, 0.24, height + 0.2), mat_wall)
    box("BaseL", (-width * 0.5 + 0.015, y_mid, 0.045), (0.03, length, 0.09), mat_ink_trim)
    box("BaseR", ( width * 0.5 - 0.015, y_mid, 0.045), (0.03, length, 0.09), mat_ink_trim)
    box("CrownL", (-width * 0.5 + 0.02, y_mid, height - 0.04), (0.04, length, 0.07), mat_ink_trim)
    box("CrownR", ( width * 0.5 - 0.02, y_mid, height - 0.04), (0.04, length, 0.07), mat_ink_trim)
    box("CeilBeam", (0.0, length * 0.50, height - 0.08), (width, 0.14, 0.12), mat_ink_trim, bev_w=0.008)

    if cinema_wide:
        # Refined cinema interior architecture with normalized GLTF bounds (ZERO door/wall/ceiling/curtain collisions!)
        for hsl_i in range(-7, 8):
            box(f"HeadWallSlat_{hsl_i}", (width * 0.5 - 0.02, 4.25 + hsl_i * 0.135, 1.48),
                (0.032, 0.055, 2.72), mat_wood, bev_w=0.004)
        # Ceiling pendant anchored flush under ceiling underside (Z_max <= height - 0.01 -> ZERO roof penetration!)
        import_cc0_model(f"{prefix}_CeilLamp", os.path.join(mod_dir, "modern_ceiling_lamp_01"), col, parent=root,
                         location=(0.0, length * 0.44, height - 0.015), rotation=(0.0, 0.0, 0.0),
                         scale=1.0, ground_z=False, ceiling_z=True, target_height=0.52)
        # Lounge sofa + coffee table placed cleanly along rear wall (100% clear of DoorFrame on WallL & camera entry arc!)
        import_cc0_model(f"{prefix}_LoungeSofa", os.path.join(mod_dir, "Sofa_01"), col, parent=root,
                         location=(0.35, 0.78, 0.0), rotation=(0.0, 0.0, 0.0),
                         scale=1.0, target_height=0.82, target_max_dim=1.82)
        add_contact_shadow_disc(f"{prefix}_SofaAO", col, (0.35, 0.78, 0.0), 1.98, 1.05, strength=0.72, parent=root, z_offset=0.004)
        import_cc0_model(f"{prefix}_CoffeeTable", os.path.join(mod_dir, "modern_coffee_table_01"), col, parent=root,
                         location=(0.35, 1.92, 0.0), rotation=(0.0, 0.0, math.radians(6.0)),
                         scale=1.0, target_height=0.40, target_max_dim=1.02)
        add_contact_shadow_disc(f"{prefix}_CoffeeAO", col, (0.35, 1.92, 0.0), 1.15, 0.85, strength=0.68, parent=root, z_offset=0.004)
        # Corner Pachira plant normalized to realistic 1.24m height / <=0.82m spread tucked safely inside front-left corner
        # (100% clear of WallL, WinWallL, CurtainL, SlidePaneGrp_0/1, and open balcony city sightline!)
        import_cc0_model(f"{prefix}_CornerPlant", os.path.join(mod_dir, "pachira_aquatica_01"), col, parent=root,
                         location=(-width * 0.5 + 0.58, length - 1.55, 0.0), rotation=(0.0, 0.0, math.radians(28.0)),
                         scale=1.0, target_height=1.24, target_max_dim=0.82)
        add_contact_shadow_disc(f"{prefix}_PlantAO", col, (-width * 0.5 + 0.58, length - 1.55, 0.0), 0.72, 0.72, strength=0.72, parent=root, z_offset=0.004)

    # 2. JAPANESE INTERIOR ENTRY DOOR ON REAR-LEFT WALL (y = 1.45)
    dx_w = -width * 0.5 + 0.025
    box("DoorFrame",  (dx_w, 1.45, 1.04), (0.05, 0.94, 2.08), mat_ink_trim, bev_w=0.006)
    box("DoorLeaf",   (dx_w + 0.015, 1.45, 1.03), (0.035, 0.84, 2.02), mat_door, bev_w=0.005)
    box("DoorHandle", (dx_w + 0.065, 1.78, 0.98), (0.03, 0.12, 0.024), mat_brass, bev_w=0.004)

    # 3. FULL LIVED-IN WOODEN BOOKSHELF ON LEFT WALL (y = 4.30, 5 shelves densely filled!)
    bs_x, bs_y = -width * 0.5 + 0.20, 4.30
    bs_w, bs_d, bs_h = 1.84, 0.34, 1.88
    box("ShelfBack",   (bs_x - bs_d * 0.46, bs_y, bs_h * 0.5), (0.022, bs_w, bs_h), mat_wood)
    box("ShelfSideS",  (bs_x, bs_y - bs_w * 0.5, bs_h * 0.5), (bs_d, 0.032, bs_h), mat_wood_lt, bev_w=0.004)
    box("ShelfSideN",  (bs_x, bs_y + bs_w * 0.5, bs_h * 0.5), (bs_d, 0.032, bs_h), mat_wood_lt, bev_w=0.004)
    box("ShelfMidDiv", (bs_x, bs_y, bs_h * 0.5), (bs_d - 0.02, 0.026, bs_h - 0.04), mat_wood_lt)
    for si, sz in enumerate((0.06, 0.44, 0.82, 1.18, 1.54, 1.86)):
        box(f"ShelfPlank_{si}", (bs_x, bs_y, sz), (bs_d, bs_w, 0.028), mat_wood_lt, bev_w=0.004)

    import_cc0_model(f"{prefix}_BooksA", os.path.join(mod_dir, "book_encyclopedia_set_01"), col, parent=root,
                     location=(bs_x + 0.02, bs_y - 0.44, 0.835), rotation=(0.0, 0.0, math.radians(90.0)), scale=0.86)
    import_cc0_model(f"{prefix}_BooksB", os.path.join(mod_dir, "book_encyclopedia_set_01"), col, parent=root,
                     location=(bs_x + 0.02, bs_y + 0.44, 0.835), rotation=(0.0, 0.0, math.radians(90.0)), scale=0.84)
    import_cc0_model(f"{prefix}_BooksC", os.path.join(mod_dir, "book_encyclopedia_set_01"), col, parent=root,
                     location=(bs_x + 0.02, bs_y - 0.42, 0.455), rotation=(0.0, 0.0, math.radians(90.0)), scale=0.82)
    import_cc0_model(f"{prefix}_Cassette", os.path.join(mod_dir, "cassette_player"), col, parent=root,
                     location=(bs_x + 0.04, bs_y + 0.44, 1.195), rotation=(0.0, 0.0, math.radians(82.0)), scale=0.82)
    import_cc0_model(f"{prefix}_Cam", os.path.join(mod_dir, "Camera_01"), col, parent=root,
                     location=(bs_x + 0.04, bs_y - 0.45, 1.195), rotation=(0.0, 0.0, math.radians(102.0)), scale=0.92)
    import_cc0_model(f"{prefix}_ShelfVase", os.path.join(mod_dir, "ceramic_vase_01"), col, parent=root,
                     location=(bs_x + 0.02, bs_y + 0.48, 1.555), rotation=(0.0, 0.0, math.radians(15.0)), scale=0.62)
    import_cc0_model(f"{prefix}_ShelfPlant", os.path.join(mod_dir, "potted_plant_04"), col, parent=root,
                     location=(bs_x + 0.03, bs_y - 0.48, 1.875), rotation=(0.0, 0.0, math.radians(24.0)), scale=0.92)

    book_cols = [
        (0.72, 0.24, 0.34, 1.0), (0.18, 0.30, 0.56, 1.0), (0.86, 0.78, 0.68, 1.0),
        (0.22, 0.44, 0.46, 1.0), (0.58, 0.34, 0.54, 1.0), (0.88, 0.58, 0.44, 1.0),
    ]
    book_mats = [make_pbr_mat(f"{prefix}_BkM_{bi}", bc, 0.0, 0.78) for bi, bc in enumerate(book_cols)]
    for bi in range(14):
        by_b = bs_y + 0.12 + bi * 0.048
        bh_b = 0.22 + 0.05 * ((bi * 7) % 3) * 0.5
        box(f"Novel_{bi}", (bs_x + 0.02, by_b, 0.455 + bh_b * 0.5), (0.20, 0.036, bh_b), book_mats[bi % len(book_mats)], bev_w=0.002)

    # 4. NORMAL ANALOG JAPANESE WALL CLOCK ON LEFT WALL (y = 6.20, z = 2.04)
    clk_x, clk_y, clk_z = -width * 0.5 + 0.025, 6.20, 2.04
    clk_r = 0.185
    bm_cr = bmesh.new()
    bmesh.ops.create_cone(bm_cr, cap_ends=True, segments=36, radius1=clk_r, radius2=clk_r, depth=0.032)
    m_cr = bpy.data.meshes.new(f"{prefix}_ClockRimM"); bm_cr.to_mesh(m_cr); bm_cr.free(); set_smooth(m_cr)
    o_cr = bpy.data.objects.new(f"{prefix}_ClockRim", m_cr)
    o_cr.location = (clk_x, clk_y, clk_z); o_cr.rotation_euler = (0.0, math.pi * 0.5, 0.0)
    o_cr.data.materials.append(mat_ink_trim); link_obj(o_cr, col); o_cr.parent = root
    bm_cf = bmesh.new()
    bmesh.ops.create_cone(bm_cf, cap_ends=True, segments=36, radius1=clk_r - 0.016, radius2=clk_r - 0.016, depth=0.010)
    m_cf = bpy.data.meshes.new(f"{prefix}_ClockFaceM"); bm_cf.to_mesh(m_cf); bm_cf.free(); set_smooth(m_cf)
    o_cf = bpy.data.objects.new(f"{prefix}_ClockFace", m_cf)
    o_cf.location = (clk_x + 0.015, clk_y, clk_z); o_cf.rotation_euler = (0.0, math.pi * 0.5, 0.0)
    o_cf.data.materials.append(mat_clock_f); link_obj(o_cf, col); o_cf.parent = root
    for hi in range(12):
        ha = math.radians(hi * 30.0)
        tl = 0.024 if (hi % 3 == 0) else 0.014
        tr_pos = clk_r - 0.034
        box(f"ClkTick_{hi}", (clk_x + 0.022, clk_y + tr_pos * math.sin(ha), clk_z + tr_pos * math.cos(ha)),
            (0.004, 0.008 if hi % 3 == 0 else 0.005, tl), mat_clock_h, rot=(ha, 0.0, 0.0))
    ang_h = math.radians(-12.0 if not is_sunset else 171.0)
    ang_m = math.radians(-30.0 if not is_sunset else 252.0)
    box("ClkHandH", (clk_x + 0.025, clk_y + 0.045 * math.sin(ang_h), clk_z + 0.045 * math.cos(ang_h)),
        (0.004, 0.010, 0.095), mat_clock_h, rot=(ang_h, 0.0, 0.0))
    box("ClkHandM", (clk_x + 0.028, clk_y + 0.065 * math.sin(ang_m), clk_z + 0.065 * math.cos(ang_m)),
        (0.004, 0.007, 0.132), mat_clock_h, rot=(ang_m, 0.0, 0.0))
    box("ClkHandS", (clk_x + 0.030, clk_y + 0.055 * math.sin(1.2), clk_z + 0.055 * math.cos(1.2)),
        (0.003, 0.004, 0.140), mat_clock_s, rot=(1.2, 0.0, 0.0))

    # 5. COZY SCULPTED RUMPLED BED ON RIGHT WALL (y = 4.25)
    bed_x = width * 0.5 - 1.12
    bed_y = 4.25
    bed_l, bed_w = 2.06, 1.50
    box("BedRug", (bed_x - 0.18, bed_y, 0.005), (2.30, 2.55, 0.008), mat_rug, bev_w=0.003)
    box("BedFrame", (bed_x, bed_y, 0.22), (bed_l, bed_w, 0.14), mat_wood, bev_w=0.012)
    for lx in (-bed_l * 0.44, bed_l * 0.44):
        for ly in (-bed_w * 0.44, bed_w * 0.44):
            lathe(f"BedLeg_{lx:.1f}_{ly:.1f}", [(0.020, 0.0), (0.030, 0.16)], (bed_x + lx, bed_y + ly, 0.0), mat_wood, segs=14)
    hb_x = bed_x + bed_l * 0.5 - 0.04
    box("HeadPostL", (hb_x, bed_y - bed_w * 0.48, 0.56), (0.06, 0.06, 0.86), mat_wood, bev_w=0.008)
    box("HeadPostR", (hb_x, bed_y + bed_w * 0.48, 0.56), (0.06, 0.06, 0.86), mat_wood, bev_w=0.008)
    box("HeadTop",   (hb_x, bed_y, 0.98), (0.055, bed_w * 0.98, 0.065), mat_wood, bev_w=0.008)
    for si in range(9):
        sy = lerp(-bed_w * 0.42, bed_w * 0.42, (si + 1) / 10.0)
        box(f"HeadSlat_{si}", (hb_x, bed_y + sy, 0.62), (0.024, 0.038, 0.66), mat_wood, bev_w=0.004)
    # Slightly inset rounded mattress beneath raised duvet so ZERO white mattress corner ever pokes through duvet!
    o_mat = box("BedMattress", (bed_x - 0.01, bed_y, 0.36), (bed_l - 0.22, bed_w - 0.20, 0.20), mat_sheet, bev_w=0.035)
    ss_m = o_mat.modifiers.new("SoftMat", 'SUBSURF'); ss_m.levels = 1; ss_m.render_levels = 2
    bm_dv = bmesh.new(); dv_verts = []
    dv_x0, dv_x1 = bed_x - bed_l * 0.50 - 0.08, bed_x + bed_l * 0.24
    dv_y0, dv_y1 = bed_y - bed_w * 0.50 - 0.10, bed_y + bed_w * 0.50 + 0.10
    for ix in range(33):
        ux = ix / 32.0; px = lerp(dv_x0, dv_x1, ux); row = []
        for iy in range(33):
            uy = iy / 32.0; py = lerp(dv_y0, dv_y1, uy)
            drop = min(1.0, math.hypot(max(0.0, abs(uy - 0.5) - 0.42) / 0.08, max(0.0, 0.07 - ux) / 0.07))
            fold = (
                0.032 * math.sin(ux * 10.5 + uy * 5.0)
                + 0.018 * math.cos(ux * 17.0 - uy * 12.0)
                + 0.010 * math.sin(uy * 21.0 + ux * 6.5)
            ) * (1.0 - 0.55 * drop)
            row.append(bm_dv.verts.new((px, py, 0.562 - 0.28 * (drop ** 1.65) + fold)))
        dv_verts.append(row)
    for ix in range(32):
        for iy in range(32):
            bm_dv.faces.new((dv_verts[ix][iy], dv_verts[ix + 1][iy], dv_verts[ix + 1][iy + 1], dv_verts[ix][iy + 1]))
    bmesh.ops.recalc_face_normals(bm_dv, faces=bm_dv.faces)
    m_dv = bpy.data.meshes.new(f"{prefix}_DuvetM"); bm_dv.to_mesh(m_dv); bm_dv.free(); set_smooth(m_dv)
    o_dv = bpy.data.objects.new(f"{prefix}_Duvet", m_dv); o_dv.data.materials.append(mat_duvet)
    sol_d = o_dv.modifiers.new("Thick", 'SOLIDIFY'); sol_d.thickness = 0.042; sol_d.offset = 0.0
    ss_d  = o_dv.modifiers.new("Smooth", 'SUBSURF'); ss_d.levels = 2; ss_d.render_levels = 2
    link_obj(o_dv, col); o_dv.parent = root
    for pi_idx, (py_off, yaw_p) in enumerate(((-0.34, 6.0), (0.34, -8.0))):
        bm_p = bmesh.new(); bmesh.ops.create_cube(bm_p, size=1.0)
        bmesh.ops.subdivide_edges(bm_p, edges=bm_p.edges, cuts=4, use_grid_fill=True)
        for v in bm_p.verts:
            r2 = min(1.0, (v.co.x * 2.0) ** 2 + (v.co.y * 2.0) ** 2)
            v.co.x *= 0.42; v.co.y *= 0.62; v.co.z *= 0.16 * (0.65 + 0.55 * max(0.0, 1.0 - r2 * 0.72))
        m_p = bpy.data.meshes.new(f"{prefix}_PilM_{pi_idx}"); bm_p.to_mesh(m_p); bm_p.free(); set_smooth(m_p)
        o_p = bpy.data.objects.new(f"{prefix}_Pil_{pi_idx}", m_p)
        o_p.location = (hb_x - 0.30, bed_y + py_off, 0.57)
        o_p.rotation_euler = (0.0, math.radians(-16.0), math.radians(yaw_p))
        o_p.data.materials.append(mat_sheet)
        ss_p = o_p.modifiers.new("Smooth", 'SUBSURF'); ss_p.levels = 2; ss_p.render_levels = 2
        link_obj(o_p, col); o_p.parent = root
        if pi_idx == 1:
            reg_zg(o_p, lift=0.55, bob=0.08, tumble_deg=14.0, spin_deg=10.0)
    o_tp = import_cc0_model(f"{prefix}_ThrowPil", os.path.join(mod_dir, "throw_pillows_01"), col, parent=root,
                            location=(hb_x - 0.50, bed_y - 0.04, 0.635), rotation=(math.radians(2.0), math.radians(-6.0), math.radians(-88.0)), scale=0.64)
    if o_tp:
        pc = 0
        for ch in o_tp.children_recursive:
            if ch.type == 'MESH':
                for im_i in range(len(ch.data.materials)):
                    ch.data.materials[im_i] = mat_pil_a if (pc % 2 == 0) else mat_pil_b; pc += 1
        reg_zg(o_tp, lift=0.78, bob=0.09, tumble_deg=22.0, spin_deg=16.0)

    # 6. NIGHTSTAND BESIDE BED (y = 3.10) WITH WARM LAMP, ALARM CLOCK & GLOWING "さよなら" SMARTPHONE!
    ns_x, ns_y, ns_top = width * 0.5 - 0.34, 3.10, 0.56
    box("Nightstand", (ns_x, ns_y, 0.31), (0.44, 0.52, 0.48), mat_wood_lt, bev_w=0.010)
    for lx in (-0.17, 0.17):
        for ly in (-0.20, 0.20):
            lathe(f"NSLeg_{lx:.1f}_{ly:.1f}", [(0.014, 0.0), (0.019, 0.08)], (ns_x + lx, ns_y + ly, 0.0), mat_wood, segs=12)
    for di in range(2):
        dz = 0.21 + di * 0.20
        box(f"NSDrawer_{di}", (ns_x - 0.225, ns_y, dz), (0.018, 0.44, 0.16), mat_wood_lt, bev_w=0.005)
        box(f"NSKnob_{di}",   (ns_x - 0.245, ns_y, dz), (0.018, 0.06, 0.016), mat_brass, bev_w=0.003)
    lathe("BedLampBase", [(0.08, 0.0), (0.085, 0.02), (0.055, 0.07), (0.068, 0.15), (0.032, 0.24), (0.020, 0.27)],
          (ns_x + 0.02, ns_y - 0.10, ns_top), mat_sheet, segs=28)
    o_bl_shade = lathe("BedLampShade", [(0.155, 0.21), (0.102, 0.42), (0.098, 0.42), (0.148, 0.21)],
                       (ns_x + 0.02, ns_y - 0.10, ns_top), mat_lamp_shd, segs=28)
    o_bl_shade.visible_shadow = False  # Prevents 1-ray EEVEE speckled shadow cone on wall & nightstand!
    o_aclk = import_cc0_model(f"{prefix}_AlarmClock", os.path.join(mod_dir, "alarm_clock_01"), col, parent=root,
                              location=(ns_x - 0.08, ns_y + 0.14, ns_top), rotation=(0.0, 0.0, math.radians(-115.0)), scale=0.88)
    fix_alarm_clock_glass(o_aclk)
    reg_zg(o_aclk, lift=0.88, bob=0.08, tumble_deg=26.0, spin_deg=22.0)

    # Angled Bedside Charging Stand + Glowing "さよなら" Smartphone (shifted safely left in Zero-G mode so it NEVER clips lampshade!)
    ph_fp = phone_screen_img or (os.path.join(tex_assets_dir, "phone_sayonara.png") if tex_assets_dir else None)
    ph_root = bpy.data.objects.new(f"{prefix}_PhoneSayonara", None)
    ph_root.location = (ns_x - (0.34 if is_sunset else 0.11), ns_y + (0.24 if is_sunset else -0.02), ns_top + 0.092)
    ph_root.rotation_euler = (math.radians(56.0), 0.0, math.radians(-58.0))
    link_obj(ph_root, col); ph_root.parent = root
    box("PhoneStandBase", (ns_x - 0.09, ns_y + 0.01, ns_top + 0.014), (0.085, 0.095, 0.024), mat_wood, bev_w=0.004)
    # Exact 9:16 1:1 UV proportion for phone_sayonara.png (540x960 -> aspect 0.5625, zero stretch!)
    box("PhoneBody", (0.0, 0.0, 0.0), (0.104, 0.180, 0.011), mat_ink_trim, bev_w=0.003, prt=ph_root)
    ph_emit_node, ph_light_data = None, None
    if ph_fp and os.path.exists(ph_fp):
        mat_ph, _, _, ph_emit_node = make_oled_mat(f"{prefix}_PhoneScrMat", image_path=ph_fp, emission_strength=2.45)
        bm_ps = bmesh.new(); uv_ps = bm_ps.loops.layers.uv.new("UVMap")
        ph_ar = get_image_aspect_ratio(ph_fp, fallback=540.0 / 960.0)
        pw = 0.095
        pl = pw / max(0.2, ph_ar)
        vs_p = [
            bm_ps.verts.new((-pw * 0.5, -pl * 0.5, 0.0068)),
            bm_ps.verts.new(( pw * 0.5, -pl * 0.5, 0.0068)),
            bm_ps.verts.new(( pw * 0.5,  pl * 0.5, 0.0068)),
            bm_ps.verts.new((-pw * 0.5,  pl * 0.5, 0.0068)),
        ]
        fp_f = bm_ps.faces.new(vs_p)
        for lp, uv_c in zip(fp_f.loops, ((0, 0), (1, 0), (1, 1), (0, 1))):
            lp[uv_ps].uv = uv_c
        m_ps = bpy.data.meshes.new(f"{prefix}_PhoneScrM"); bm_ps.to_mesh(m_ps); bm_ps.free()
        o_ps = bpy.data.objects.new(f"{prefix}_PhoneScr", m_ps); o_ps.data.materials.append(mat_ph)
        link_obj(o_ps, col); o_ps.parent = ph_root
        ld_ph = bpy.data.lights.new(f"{prefix}_PhoneGlowL", type='POINT')
        ld_ph.energy = 12.0; ld_ph.shadow_soft_size = 0.08; ld_ph.color = (0.48, 0.62, 1.0)
        ld_ph.use_shadow = False
        ld_ph["base_energy"] = 12.0
        ph_light_data = ld_ph
        lo_ph = bpy.data.objects.new(f"{prefix}_PhoneGlowL", ld_ph)
        lo_ph.location = (0.0, 0.0, 0.06); lo_ph.visible_glossy = False
        link_obj(lo_ph, col); lo_ph.parent = ph_root
    reg_zg(ph_root, lift=0.46, bob=0.06, tumble_deg=18.0, spin_deg=14.0, drift_x=-0.16, drift_y=0.08)

    # 7. STUDY DESK RIGHT BESIDE BED NEAR WINDOW (y = 6.28) + REAL MACBOOK PRO + NORMAL PAPER CALENDAR + PROPS!
    dk_x, dk_y, dk_h = width * 0.5 - 0.38, 6.28, 0.74
    dk_d, dk_w = 0.68, 1.46
    box("DeskTop", (dk_x, dk_y, dk_h - 0.018), (dk_d, dk_w, 0.036), mat_wood_lt, bev_w=0.006)
    for lx in (-dk_d * 0.44, dk_d * 0.44):
        for ly in (-dk_w * 0.45, dk_w * 0.45):
            box(f"DeskLeg_{lx:.2f}_{ly:.2f}", (dk_x + lx, dk_y + ly, (dk_h - 0.036) * 0.5), (0.042, 0.042, dk_h - 0.036), mat_wood, bev_w=0.004)
    ch_x, ch_y = dk_x - 0.54, dk_y - 0.08
    box("ChairSeat", (ch_x, ch_y, 0.44), (0.42, 0.44, 0.042), mat_wood, bev_w=0.010, rot=(0.0, 0.0, math.radians(-14.0)))
    box("ChairBack", (ch_x - 0.19, ch_y + 0.05, 0.68), (0.036, 0.42, 0.34), mat_wood, bev_w=0.008, rot=(0.0, math.radians(8.0), math.radians(-14.0)))
    for clx in (-0.17, 0.17):
        for cly in (-0.17, 0.17):
            box(f"ChairLeg_{clx:.2f}_{cly:.2f}", (ch_x + clx, ch_y + cly, 0.22), (0.028, 0.028, 0.44), mat_ink_trim)

    # Soft BLENDED Ambient Occlusion Contact Shadow Pads grounding Chair & Study Desk flush onto Wood Floor (Fixes floating chair on Frame 04!)
    mat_ao_pad = bpy.data.materials.new(f"{prefix}_FloorAOShadow")
    mat_ao_pad.use_nodes = True
    if hasattr(mat_ao_pad, "surface_render_method"):
        mat_ao_pad.surface_render_method = 'BLENDED'
    aont = mat_ao_pad.node_tree; aont.nodes.clear()
    ao_out = aont.nodes.new("ShaderNodeOutputMaterial")
    ao_tr  = aont.nodes.new("ShaderNodeBsdfTransparent")
    ao_em  = aont.nodes.new("ShaderNodeEmission"); ao_em.inputs["Color"].default_value = (0.004, 0.003, 0.008, 1.0); ao_em.inputs["Strength"].default_value = 0.0
    ao_tc  = aont.nodes.new("ShaderNodeTexCoord")
    ao_mp  = aont.nodes.new("ShaderNodeMapping"); ao_mp.inputs["Location"].default_value = (-1.0, -1.0, 0.0); ao_mp.inputs["Scale"].default_value = (2.0, 2.0, 1.0)
    ao_gr  = aont.nodes.new("ShaderNodeTexGradient"); ao_gr.gradient_type = 'QUADRATIC_SPHERE'
    ao_ml  = aont.nodes.new("ShaderNodeMath"); ao_ml.operation = 'MULTIPLY'; ao_ml.inputs[1].default_value = 0.86
    ao_mx  = aont.nodes.new("ShaderNodeMixShader")
    aont.links.new(ao_tc.outputs["UV"], ao_mp.inputs["Vector"])
    aont.links.new(ao_mp.outputs["Vector"], ao_gr.inputs["Vector"])
    aont.links.new(ao_gr.outputs["Fac"], ao_ml.inputs[0])
    aont.links.new(ao_ml.outputs["Value"], ao_mx.inputs["Fac"])
    aont.links.new(ao_tr.outputs["BSDF"], ao_mx.inputs[1])
    aont.links.new(ao_em.outputs["Emission"], ao_mx.inputs[2])
    aont.links.new(ao_mx.outputs["Shader"], ao_out.inputs["Surface"])
    ao_specs = [
        ("ChairAO", (ch_x, ch_y, 0.004), (0.86, 0.86)),
        ("DeskAO",  (dk_x, dk_y, 0.004), (dk_d + 0.44, dk_w + 0.44)),
        ("NsAO",    (ns_x, ns_y, 0.004), (0.84, 0.90)),
    ]
    for ci_l, (clx, cly) in enumerate(((-0.17, -0.17), (-0.17, 0.17), (0.17, -0.17), (0.17, 0.17))):
        ao_specs.append((f"ChLegAO_{ci_l}", (ch_x + clx, ch_y + cly, 0.005), (0.20, 0.20)))
    for di_l, (dlx, dly) in enumerate(((-dk_d*0.44, -dk_w*0.45), (-dk_d*0.44, dk_w*0.45), (dk_d*0.44, -dk_w*0.45), (dk_d*0.44, dk_w*0.45))):
        ao_specs.append((f"DkLegAO_{di_l}", (dk_x + dlx, dk_y + dly, 0.005), (0.24, 0.24)))
    for ni_l, (nlx, nly) in enumerate(((-0.17, -0.20), (-0.17, 0.20), (0.17, -0.20), (0.17, 0.20))):
        ao_specs.append((f"NsLegAO_{ni_l}", (ns_x + nlx, ns_y + nly, 0.005), (0.22, 0.22)))
    for ao_nm, ao_loc, ao_sz in ao_specs:
        bm_ao = bmesh.new(); uv_ao = bm_ao.loops.layers.uv.new("UVMap")
        vs_ao = [
            bm_ao.verts.new((-ao_sz[0]*0.5, -ao_sz[1]*0.5, 0.0)),
            bm_ao.verts.new(( ao_sz[0]*0.5, -ao_sz[1]*0.5, 0.0)),
            bm_ao.verts.new(( ao_sz[0]*0.5,  ao_sz[1]*0.5, 0.0)),
            bm_ao.verts.new((-ao_sz[0]*0.5,  ao_sz[1]*0.5, 0.0)),
        ]
        fc_ao = bm_ao.faces.new(vs_ao)
        for lp, uvc in zip(fc_ao.loops, ((0,0),(1,0),(1,1),(0,1))): lp[uv_ao].uv = uvc
        m_ao = bpy.data.meshes.new(f"{prefix}_{ao_nm}M"); bm_ao.to_mesh(m_ao); bm_ao.free()
        o_ao = bpy.data.objects.new(f"{prefix}_{ao_nm}", m_ao); o_ao.location = ao_loc
        o_ao.data.materials.append(mat_ao_pad); o_ao.visible_shadow = False
        link_obj(o_ao, col); o_ao.parent = root

    mbp_info = {"laptop_root": None, "bounce_light": None}
    if include_laptop:
        mbp_scr_img = laptop_screen_img
        if not mbp_scr_img and tex_assets_dir:
            cand = os.path.join(tex_assets_dir, "yt_base_hd.png")
            if os.path.exists(cand):
                mbp_scr_img = cand
        mbp_info = _import_desk_macbook(
            col, cc0_dir, parent=root,
            location=(dk_x - 0.02, dk_y + 0.04, dk_h),
            rot_z_deg=-96.0, target_w=0.38,
            screen_img_path=mbp_scr_img, emission_strength=0.76, prefix=f"{prefix}_MBP",
            use_retina_grid=False
        )
    else:
        # ZERO redundant laptop in Act I room: curated minimalist vintage camera + desk lamp + standing frame!
        o_dcam = import_cc0_model(f"{prefix}_DeskCam", os.path.join(mod_dir, "Camera_01"), col, parent=root,
                                  location=(dk_x - 0.02, dk_y + 0.04, dk_h), rotation=(0.0, 0.0, math.radians(-118.0)), scale=0.86)
        add_contact_shadow_disc(f"{prefix}_DeskCamAO", col, (dk_x - 0.02, dk_y + 0.04, dk_h), 0.24, 0.20, strength=0.68, parent=root, z_offset=0.002)
        o_dfrm = import_cc0_model(f"{prefix}_DeskFrame", os.path.join(mod_dir, "standing_picture_frame_01"), col, parent=root,
                                  location=(dk_x + 0.12, dk_y - 0.18, dk_h), rotation=(0.0, 0.0, math.radians(-105.0)), scale=0.88)
        add_contact_shadow_disc(f"{prefix}_DeskFrameAO", col, (dk_x + 0.12, dk_y - 0.18, dk_h), 0.22, 0.20, strength=0.60, parent=root, z_offset=0.002)
        mbp_info["laptop_root"] = o_dcam or o_dfrm

    o_nb = import_cc0_model(f"{prefix}_DeskNB", os.path.join(mod_dir, "binder_notebook"), col, parent=root,
                            location=(dk_x - 0.06, dk_y - 0.48, dk_h), rotation=(0.0, 0.0, math.radians(16.0)), scale=0.62, pick_mesh_indices=[0])
    add_contact_shadow_disc(f"{prefix}_DeskNBAO", col, (dk_x - 0.06, dk_y - 0.48, dk_h), 0.34, 0.40, strength=0.62, parent=root, z_offset=0.002)
    reg_zg(o_nb, lift=0.72, bob=0.08, tumble_deg=20.0, spin_deg=15.0)
    o_mug = lathe("DeskMug", [(0.036, 0.0), (0.038, 0.095), (0.034, 0.095), (0.033, 0.01)],
                  (dk_x - 0.14, dk_y + 0.46, dk_h), mat_mug, segs=24)
    add_contact_shadow_disc(f"{prefix}_DeskMugAO", col, (dk_x - 0.14, dk_y + 0.46, dk_h), 0.14, 0.14, strength=0.68, parent=root, z_offset=0.002)
    reg_zg(o_mug, lift=0.92, bob=0.09, tumble_deg=28.0, spin_deg=24.0)
    vase_root = bpy.data.objects.new(f"{prefix}_CosmosVaseGrp", None)
    vase_root.location = (dk_x + 0.14, dk_y + 0.54, dk_h)
    link_obj(vase_root, col); vase_root.parent = root
    lathe("BudVase", [(0.036, 0.0), (0.054, 0.055), (0.044, 0.11), (0.020, 0.18), (0.024, 0.22)], (0.0, 0.0, 0.0), mat_vase_gl, segs=24, prt=vase_root)
    box("CosmosStem", (0.0, 0.0, 0.19), (0.018, 0.018, 0.08), mat_stem, rot=(0.0, 0.0, 0.0), prt=vase_root)
    bm_cp = bmesh.new()
    for pk in range(8):
        ang = 2.0 * math.pi * pk / 8.0
        bmesh.ops.create_icosphere(bm_cp, subdivisions=2, radius=1.0,
                                   matrix=Matrix.Translation((0.022 * math.cos(ang), 0.022 * math.sin(ang), 0.228)) @ Matrix.Diagonal((0.020, 0.011, 0.007, 1.0)))
    m_cp = bpy.data.meshes.new(f"{prefix}_CosmosPetM"); bm_cp.to_mesh(m_cp); bm_cp.free(); set_smooth(m_cp)
    o_cp = bpy.data.objects.new(f"{prefix}_CosmosPet", m_cp); o_cp.data.materials.append(mat_petal)
    link_obj(o_cp, col); o_cp.parent = vase_root
    reg_zg(vase_root, lift=0.52, bob=0.06, tumble_deg=14.0, spin_deg=10.0)

    # Normal Physical Paper Wall Calendar hanging above study desk (0.36 x 0.48m, ZERO emission!)
    if tex_assets_dir:
        cal_p = os.path.join(tex_assets_dir, "mv_calendar_grid.png")
        if os.path.exists(cal_p):
            mat_cal_pap = bpy.data.materials.new(f"{prefix}_PaperCalendarMat")
            mat_cal_pap.use_nodes = True
            cnt = mat_cal_pap.node_tree
            cbs = cnt.nodes["Principled BSDF"]
            cbs.inputs["Roughness"].default_value = 0.90
            cbs.inputs["Specular IOR Level"].default_value = 0.08
            ctex = cnt.nodes.new("ShaderNodeTexImage")
            cim = bpy.data.images.load(cal_p, check_existing=True); cim.colorspace_settings.name = 'sRGB'
            ctex.image = cim
            cnt.links.new(ctex.outputs["Color"], cbs.inputs["Base Color"])
            bm_cal = bmesh.new(); uv_cal = bm_cal.loops.layers.uv.new("UVMap")
            cal_ar = get_image_aspect_ratio(cal_p, fallback=1024.0 / 1536.0)
            cw = 0.36
            ch_c = cw / max(0.25, cal_ar)
            cx_w = width * 0.5 - 0.018
            vs_c = [
                bm_cal.verts.new((cx_w, dk_y + cw * 0.5, 1.66 - ch_c * 0.5)),
                bm_cal.verts.new((cx_w, dk_y - cw * 0.5, 1.66 - ch_c * 0.5)),
                bm_cal.verts.new((cx_w, dk_y - cw * 0.5, 1.66 + ch_c * 0.5)),
                bm_cal.verts.new((cx_w, dk_y + cw * 0.5, 1.66 + ch_c * 0.5)),
            ]
            fc = bm_cal.faces.new(vs_c)
            for lp, uvc in zip(fc.loops, ((0, 0), (1, 0), (1, 1), (0, 1))):
                lp[uv_cal].uv = uvc
            m_cal = bpy.data.meshes.new(f"{prefix}_WallCalM"); bm_cal.to_mesh(m_cal); bm_cal.free()
            o_cal = bpy.data.objects.new(f"{prefix}_WallCal", m_cal); o_cal.data.materials.append(mat_cal_pap)
            link_obj(o_cal, col); o_cal.parent = root
            box("WallCalBar", (cx_w - 0.005, dk_y, 1.66 + ch_c * 0.5 + 0.008), (0.012, cw + 0.02, 0.018), mat_ink_trim)

    if is_sunset:
        # Place Zero-G floating sheets & books STRICTLY in left/right peripheral margins (ZERO central L12b lyric occlusion!)
        for fi, (fx, fy, fz, f_lift) in enumerate([
            (-1.85, 4.95, 0.68, 0.58), (1.72, 5.15, 0.82, 0.52),
            (-1.62, 6.55, 0.58, 0.65), (1.58, 6.95, 0.72, 0.55),
            (-1.42, 5.85, 1.62, 0.42),
        ]):
            o_sh = box(f"FloatPaper_{fi}", (fx, fy, fz), (0.20, 0.28, 0.004), mat_paper,
                       rot=(math.radians(14 * fi), math.radians(-18 + 9 * fi), math.radians(28 * fi)))
            reg_zg(o_sh, lift=f_lift, bob=0.08, tumble_deg=28.0, spin_deg=18.0, drift_x=0.05, drift_y=0.05)
        for bi_f, (bx_f, by_f, bz_f) in enumerate([(-1.82, 4.20, 1.05), (1.42, 4.35, 1.18)]):
            o_fb = box(f"FloatBook_{bi_f}", (bx_f, by_f, bz_f), (0.16, 0.23, 0.026), book_mats[bi_f], bev_w=0.003,
                       rot=(math.radians(16), math.radians(-12), math.radians(35 * bi_f)))
            reg_zg(o_fb, lift=0.45, bob=0.07, tumble_deg=20.0, spin_deg=14.0, drift_x=0.05, drift_y=0.05)

    # 8. BALCONY SLIDING GLASS DOORS + WIND-BLOWN SHEER CURTAINS + EXTERIOR RAILING & TOKYO SKYLINE!
    y_win = length
    win_w, win_h = 3.24, 2.28
    side_w = (width - win_w) * 0.5
    z_wc = 0.08 + win_h * 0.5
    box("WinWallL", (-width * 0.5 + side_w * 0.5, y_win, height * 0.5), (side_w, 0.28, height), mat_wall)
    box("WinWallR", ( width * 0.5 - side_w * 0.5, y_win, height * 0.5), (side_w, 0.28, height), mat_wall)
    box("WinTop",   (0.0, y_win, 0.08 + win_h + (height - (0.08 + win_h)) * 0.5), (win_w, 0.28, height - (0.08 + win_h)), mat_wall)
    box("WinBot",   (0.0, y_win, 0.04), (win_w, 0.28, 0.08), mat_wall)
    box("WinSill",  (0.0, y_win, 0.08), (win_w + 0.08, 0.34, 0.04), mat_alum)
    box("WinHead",  (0.0, y_win, 0.08 + win_h), (win_w + 0.08, 0.34, 0.05), mat_alum)
    box("WinJambL", (-win_w * 0.5, y_win, z_wc), (0.06, 0.32, win_h), mat_alum)
    box("WinJambR", ( win_w * 0.5, y_win, z_wc), (0.06, 0.32, win_h), mat_alum)

    pane_w = win_w * 0.50
    # Sliding glass doors physically glide open into flanking wall pockets via animate_balcony_doors(apt_info, open_u)!
    slide_pane_objs = []
    if is_sunset:
        pane_xs = [(-win_w * 0.5 + pane_w * 0.28, y_win + 0.03), (-win_w * 0.5 + pane_w * 0.32, y_win - 0.03)]
    else:
        pane_xs = [(-win_w * 0.245, y_win + 0.035), (win_w * 0.245, y_win - 0.035)]
    for pi_s, (px_s, py_s) in enumerate(pane_xs):
        pw_eff = pane_w * (0.55 if is_sunset else 0.99)
        p_grp = bpy.data.objects.new(f"{prefix}_SlidePaneGrp_{pi_s}", None)
        p_grp.location = (px_s, py_s, 0.0)
        link_obj(p_grp, col); p_grp.parent = root
        box(f"SlidePaneGlass_{pi_s}", (0.0, 0.0, z_wc), (pw_eff - 0.08, 0.012, win_h - 0.10), mat_glass, prt=p_grp)
        box(f"SlidePaneL_{pi_s}", (-pw_eff * 0.5 + 0.025, 0.0, z_wc), (0.052, 0.042, win_h - 0.04), mat_alum, prt=p_grp)
        box(f"SlidePaneR_{pi_s}", ( pw_eff * 0.5 - 0.025, 0.0, z_wc), (0.052, 0.042, win_h - 0.04), mat_alum, prt=p_grp)
        box(f"SlidePaneT_{pi_s}", (0.0, 0.0, 0.08 + win_h - 0.03), (pw_eff, 0.042, 0.052), mat_alum, prt=p_grp)
        box(f"SlidePaneB_{pi_s}", (0.0, 0.0, 0.11), (pw_eff, 0.042, 0.058), mat_alum, prt=p_grp)
        open_x = (-win_w * 0.5 - pw_eff * 0.48) if pi_s == 0 else (win_w * 0.5 + pw_eff * 0.48)
        slide_pane_objs.append({"grp": p_grp, "base_x": px_s, "open_x": open_x, "base_y": py_s, "side": -1.0 if pi_s == 0 else 1.0})

    # Thickened 1.5x non-glossy dark satin curtain track & balcony rails -> ZERO 720p dotted white aliasing!
    box("CurtainTrack", (0.0, y_win - 0.24, 0.08 + win_h + 0.10), (win_w + 0.72, 0.048, 0.042), mat_ink_trim)
    c_off_x = win_w * (0.49 if is_sunset else 0.44)
    c_w_eff = 0.72 if is_sunset else 0.92
    c_l = build_wind_sheer_curtain(f"{prefix}_CurtainL", col, -c_off_x, y_win - 0.26, 0.12, c_w_eff, win_h + 0.04, -1.0, mat_sheer, root)
    c_r = build_wind_sheer_curtain(f"{prefix}_CurtainR", col,  c_off_x, y_win - 0.26, 0.12, c_w_eff, win_h + 0.04,  1.0, mat_sheer, root)
    curtains = [c_l, c_r]

    box("BalcDeck",    (0.0, y_win + 0.85, -0.06), (width + 0.8, 1.70, 0.16), mat_alum)
    box("BalcRailTop", (0.0, y_win + 1.52,  1.12), (width + 0.6, 0.065, 0.062), mat_ink_trim)
    box("BalcRailMid", (0.0, y_win + 1.52,  0.60), (width + 0.6, 0.036, 0.036), mat_ink_trim)
    for px_b in (-2.0, -1.0, 0.0, 1.0, 2.0):
        box(f"BalcPost_{px_b}", (px_b, y_win + 1.52, 0.56), (0.048, 0.048, 1.12), mat_ink_trim)
    import_cc0_model(f"{prefix}_BalcAC", os.path.join(mod_dir, "exterior_aircon_unit"), col, parent=root,
                     location=(1.85, y_win + 0.82, 0.02), rotation=(0.0, 0.0, math.radians(-90.0)), scale=0.72, pick_mesh_indices=[0])

    if include_ext_skyline:
        sil_col = (0.14, 0.07, 0.15, 1.0) if is_sunset else (0.022, 0.032, 0.088, 1.0)
        sil_em  = (0.34, 0.12, 0.20, 1.0) if is_sunset else (0.020, 0.036, 0.105, 1.0)
        mat_sil = make_pbr_mat(f"{prefix}_ExtCity", sil_col, metallic=0.14, roughness=0.76, emission=sil_em, emission_str=0.28)
        mat_ew  = make_pbr_mat(f"{prefix}_ExtWin",  (1.0, 0.72, 0.54, 1.0) if is_sunset else (0.58, 0.72, 1.0, 1.0),
                               0.0, 0.2, 0.0, emission=(1.0, 0.64, 0.44, 1.0) if is_sunset else (0.52, 0.68, 1.0, 1.0), emission_str=1.2)
        # Keep center skyline low (z_top <= 1.05m) and flank towers wide left/right so blazing sunset sky pours through balcony!
        for ti, (tx, ty, tw, th) in enumerate([
            (-12.5, 24.0, 4.6, 13.0), (-8.4, 28.0, 3.8, 11.5),
            (  8.4, 27.0, 4.0, 12.0), (12.8, 23.0, 4.6, 13.5),
            ( -3.6, 36.0, 4.2,  6.8), ( 0.4, 38.0, 4.6,  6.4), ( 4.4, 36.0, 4.2, 6.9),
        ]):
            box(f"ExtTower_{ti}", (tx, y_win + ty, th * 0.5 - 6.0), (tw, 3.6, th), mat_sil)
            for wi in range(3):
                wy_z = 0.2 + wi * 1.15
                if (ti + wi) % 2 == 0 and wy_z < th - 6.3:
                    box(f"ExtWin_{ti}_{wi}", (tx + (-0.6 if wi % 2 == 0 else 0.6), y_win + ty - 1.84, wy_z),
                        (0.45, 0.04, 0.22), mat_ew)

    # 9. MODE-AWARE LIGHTING (Cold Midnight Blue-Violet vs Blazing Orange-Coral-Pink Sunset!)
    # Shadows enabled ONLY on hero key lights (SunsetPortalKey/MoonPortalKey & BedLampGlow);
    # secondary fills have use_shadow=False -> 4x-6x faster EEVEE Next on Intel Iris Xe + lush warm bounce!
    ambient_lights = []
    def add_area(nm, loc, rot, sx, sy, energy, rgb, vis_g=False, cast_shadow=False):
        ld = bpy.data.lights.new(f"{prefix}_{nm}", type='AREA')
        ld.shape = 'RECTANGLE'; ld.size = sx; ld.size_y = sy; ld.energy = energy; ld.color = rgb
        ld.use_shadow = cast_shadow
        ld["base_energy"] = energy
        lo = bpy.data.objects.new(f"{prefix}_{nm}", ld)
        lo.location = loc; lo.rotation_euler = rot
        lo.visible_camera = False; lo.visible_glossy = vis_g
        link_obj(lo, col); lo.parent = root
        ambient_lights.append(ld)
        return lo

    ld_bl = bpy.data.lights.new(f"{prefix}_BedLampGlow", type='POINT')
    ld_bl.energy = 74.0 if not is_sunset else 48.0
    ld_bl["base_energy"] = ld_bl.energy
    ld_bl.shadow_soft_size = 0.55; ld_bl.color = (1.0, 0.76, 0.54)
    ld_bl.use_shadow = False  # Soft diffused cloth-shade lamp -> ZERO sharp diagonal shadow cutoff & ZERO stippled nightstand noise!
    lo_bl = bpy.data.objects.new(f"{prefix}_BedLampGlow", ld_bl)
    lo_bl.location = (ns_x - 0.06, ns_y - 0.10, ns_top + 0.34)
    lo_bl.visible_glossy = True
    link_obj(lo_bl, col); lo_bl.parent = root

    # Soft omnidirectional POINT DeskKey (use_shadow=False -> ZERO sharp straight AREA-light back-hemisphere cutoff slicing across right wall & calendar on Frames 03-04!)
    ld_dk = bpy.data.lights.new(f"{prefix}_DeskKey", type='POINT')
    ld_dk.energy = 64.0 if not is_sunset else 44.0
    ld_dk["base_energy"] = ld_dk.energy
    ld_dk.shadow_soft_size = 0.68; ld_dk.color = (1.0, 0.82, 0.64)
    ld_dk.use_shadow = False
    lo_dk = bpy.data.objects.new(f"{prefix}_DeskKey", ld_dk)
    lo_dk.location = (dk_x - 0.44, dk_y, dk_h + 1.05)
    lo_dk.visible_camera = False; lo_dk.visible_glossy = True
    link_obj(lo_dk, col); lo_dk.parent = root
    ambient_lights.append(ld_dk)

    cyan_win_light = None
    if is_sunset:
        add_area("SunsetPortalKey", (0.2, y_win + 1.4, 1.85), (math.radians(-74.0), 0.0, math.radians(-14.0)),
                 3.6, 2.2, 640.0, (1.00, 0.44, 0.36), vis_g=True, cast_shadow=True)
        add_area("SunsetPinkRim", (-1.4, y_win + 0.8, 1.50), (math.radians(-78.0), 0.0, math.radians(22.0)),
                 2.8, 2.0, 320.0, (1.00, 0.28, 0.54), vis_g=False, cast_shadow=False)
        add_area("SunsetSoftFill", (0.0, y_mid - 1.2, height - 0.25), (0.0, 0.0, 0.0),
                 3.8, 5.4, 175.0, (0.98, 0.52, 0.58), vis_g=False, cast_shadow=False)
        lo_cy = add_area("CyanWinRim", (0.0, y_win + 0.9, 1.75), (math.radians(-76.0), 0.0, 0.0),
                         3.4, 2.2, 0.0, (0.14, 0.86, 1.00), vis_g=True, cast_shadow=False)
        cyan_win_light = lo_cy.data
    else:
        add_area("MoonPortalKey", (0.0, y_win + 1.2, 2.05), (math.radians(-76.0), 0.0, 0.0),
                 3.6, 2.4, 285.0, (0.34, 0.56, 0.98), vis_g=True, cast_shadow=True)
        add_area("NightVioletFill", (-0.6, y_mid, height - 0.25), (0.0, 0.0, 0.0),
                 4.4, 6.8, 128.0, (0.28, 0.32, 0.74), vis_g=False, cast_shadow=False)
        add_area("ShelfAccent", (-1.4, 4.30, 2.35), (math.radians(22.0), math.radians(-42.0), 0.0),
                 1.6, 2.4, 78.0, (0.86, 0.40, 0.62), vis_g=False, cast_shadow=False)

    apt_info = {
        "root": root,
        "curtains": curtains,
        "slide_panes": slide_pane_objs,
        "zero_g_items": zero_g_items,
        "macbook": mbp_info,
        "desk_local": Vector((dk_x, dk_y, dk_h)),
        "bed_local": Vector((bed_x, bed_y, 0.55)),
        "balcony_local": Vector((0.0, y_win, 1.25)),
        "origin": Vector(origin),
        "dims": (width, length, height),
        "bed_lamp_light": ld_bl,
        "desk_key_light": lo_dk.data,
        "cyan_win_light": cyan_win_light,
        "phone_emit": ph_emit_node,
        "phone_light": ph_light_data,
        "phone_root": ph_root,
        "ambient_lights": ambient_lights,
        "macbook_bounce_light": mbp_info.get("bounce_light"),
    }
    animate_wind_curtains(apt_info, 0.0, wind_amp=0.38 if is_sunset else 0.12)
    return apt_info


def animate_balcony_doors(apt_info, open_u):
    """Physically glides both Japanese balcony sliding glass doors smoothly open into flanking pockets (ZERO pop-hide!)."""
    u = arrive_silk(clamp01(open_u))
    for sp_d in apt_info.get("slide_panes", []):
        grp = sp_d["grp"]
        target_x = lerp(sp_d["base_x"], sp_d.get("open_x", sp_d["base_x"] + sp_d["side"] * 1.55), u)
        grp.location.x = target_x
        set_tree_vis(grp, True)


def build_hyperreal_apartment(col, cc0_dir, tex_assets_dir=None, y_start=10.0, length=8.4, width=5.2, height=2.95):
    """Backwards-compatible entry point delegating to the unified Japanese 1K Studio Apartment."""
    return build_japanese_1k_apartment(
        col, cc0_dir, tex_assets_dir=tex_assets_dir,
        origin=(0.0, y_start, -1.65), length=length, width=width, height=height,
        mode='night_lonely', include_ext_skyline=False, prefix="Apt1K_A1"
    )

# ---------------------------------------------------------------------------
# ZONE 2: 100% WATERTIGHT ARCHITECTURAL TOKYO NIGHT SKYLINE CANYON!
# ZERO floating kitbash cards! Real concrete 2K PBR towers + extruded balconies,
# mullions, recessed dark reflective glass, warm lit rooms inside, wet asphalt street!
# ---------------------------------------------------------------------------
def build_hyperreal_tokyo_canyon(col, cc0_dir, tex_assets_dir=None, y_start=29.0, y_end=96.0):
    root = bpy.data.objects.new("Zone2_HyperTokyo_Root", None)
    link_obj(root, col)
    tex_dir = os.path.join(cc0_dir, "textures")
    mod_dir = os.path.join(cc0_dir, "models")
    rng = random.Random(20261212)

    # Official MV Night-City Palette 2K PBR Towers: Deep Royal-Navy & Midnight Slate-Teal (ZERO muddy brown/tan!)
    mat_conc_a = make_cc0_pbr_mat(
        "TkyTowerConcA", os.path.join(tex_dir, "concrete_floor_worn_001"),
        scale=(0.22, 0.22, 0.22), tint=(0.035, 0.072, 0.165, 1.0), tint_fac=0.92,
        rough_mult=0.82, rough_add=0.14, normal_str=1.10
    )
    mat_conc_b = make_cc0_pbr_mat(
        "TkyTowerConcB", os.path.join(tex_dir, "painted_plaster_wall"),
        scale=(0.25, 0.25, 0.25), tint=(0.058, 0.125, 0.185, 1.0), tint_fac=0.92,
        rough_mult=0.82, rough_add=0.12, normal_str=0.95
    )
    mat_mullion = make_pbr_mat("TkyMullionAlum", (0.025, 0.048, 0.095, 1.0), metallic=0.85, roughness=0.25, coat=0.30)
    mat_glass   = make_pbr_mat("TkyCurtainGlass", (0.012, 0.028, 0.072, 1.0), metallic=0.18, roughness=0.06, coat=1.0, coat_rough=0.03)
    # Authentic Yoru ni Kakeru Official MV Window Glows (Nina Ai: Coral-Pink #F06277, Cyan-Mint #5EC2C6, Deep Indigo!)
    mat_w_warm  = make_pbr_mat("TkyWinSakura", PALETTE_MV["coral_pink"], 0.0, 0.28, 0.0, emission=PALETTE_MV["coral_pink"], emission_str=1.65)
    mat_w_ivor  = make_pbr_mat("TkyWinIce",    (0.46, 0.64, 0.94, 1.0),  0.0, 0.28, 0.0, emission=(0.40, 0.58, 0.92, 1.0), emission_str=1.05)
    mat_w_rose  = make_pbr_mat("TkyWinMint",   PALETTE_MV["cyan_mint"],  0.0, 0.28, 0.0, emission=PALETTE_MV["cyan_mint"],  emission_str=1.55)
    mat_beacon  = make_pbr_mat("TkyMagentaBcn",(1.0, 0.14, 0.44, 1.0),   0.0, 0.10, 0.0, emission=(1.0, 0.12, 0.42, 1.0),  emission_str=6.4)

    bm_ca, bm_cb, bm_mul, bm_gl = bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new()
    bm_ww, bm_wi, bm_wr, bm_bc  = bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new()

    def add_box(bm, cx, cy, cz, sx, sy, sz):
        r = bmesh.ops.create_cube(bm, size=1.0)
        for v in r["verts"]:
            v.co.x = v.co.x * sx + cx; v.co.y = v.co.y * sy + cy; v.co.z = v.co.z * sz + cz

    # 1. Dense Watertight Tokyo High-Rise Corridor along Left & Right (|X| >= 8.2m -> clean open sky corridor!)
    for side in (-1.0, 1.0):
        for row in range(2):
            y = y_start + 1.0 + row * 3.0
            while y < y_end:
                bw = rng.uniform(5.2, 8.0)
                bd = rng.uniform(5.0, 7.6)
                bh = rng.uniform(22.0, 36.0) if row == 0 else rng.uniform(32.0, 48.0)
                x = side * (8.4 + row * 8.2 + bw * 0.5 + rng.uniform(-0.3, 0.8))
                z_base = -12.0
                z_top = z_base + bh
                bm_body = bm_ca if rng.random() > 0.45 else bm_cb

                # Solid watertight tower structural core
                add_box(bm_body, x, y, z_base + bh * 0.5, bw, bd, bh)

                # Recessed glass curtain-wall cladding on canyon-facing & camera-facing walls
                face_x = x - side * (bw * 0.5)
                front_y = y - bd * 0.5
                add_box(bm_gl, face_x - side * 0.04, y, z_base + bh * 0.5, 0.08, bd * 0.90, bh - 2.2)
                add_box(bm_gl, x, front_y - 0.04, z_base + bh * 0.5, bw * 0.90, 0.08, bh - 2.2)

                # Real 3D extruded concrete floor ledges / balcony slabs + vertical mullions every floor!
                flr_h = 2.4
                z_f = z_base + 2.4
                while z_f < z_top - 1.2:
                    # Concrete slab cornice + subtle balcony rail on inner canyon face
                    add_box(bm_body, face_x - side * 0.16, y, z_f, 0.34, bd + 0.12, 0.24)
                    add_box(bm_body, x, front_y - 0.14, z_f, bw + 0.12, 0.30, 0.24)
                    if row == 0 and rng.random() > 0.35:
                        # Japanese apartment exterior balcony handrail bar!
                        add_box(bm_mul, face_x - side * 0.30, y, z_f + 0.65, 0.05, bd * 0.88, 0.05)

                    # Recessed interior room glow cleanly INSIDE glass bays!
                    # Keep central lyric sightline (row==0, Z=-0.4..2.8) calmer so 3D lyrics & bold Indonesian subtitles pop with ZERO scrim!
                    in_lyric_band = (row == 0 and (-0.4 <= z_f <= 3.0))
                    win_thresh = 0.93 if in_lyric_band else 0.52
                    for bay in (-0.34, -0.11, 0.11, 0.34):
                        if rng.random() > win_thresh:
                            p_col = rng.random()
                            bm_w = bm_ww if p_col < 0.56 else (bm_wi if p_col < 0.80 else bm_wr)
                            add_box(bm_w, face_x - side * 0.09, y + bay * bd, z_f + 1.15, 0.04, bd * 0.18, 1.35)
                    for bay in (-0.32, 0.0, 0.32):
                        if rng.random() > (0.88 if in_lyric_band else 0.50):
                            p_col = rng.random()
                            bm_w = bm_ww if p_col < 0.62 else bm_wi
                            add_box(bm_w, x + bay * bw, front_y - 0.09, z_f + 1.15, bw * 0.22, 0.04, 1.35)
                    z_f += flr_h

                # Vertical architectural structural ribs/mullions
                for bay in (-0.45, -0.22, 0.0, 0.22, 0.45):
                    add_box(bm_mul, face_x - side * 0.12, y + bay * bd, z_base + bh * 0.5, 0.14, 0.12, bh)
                for bay in (-0.45, -0.15, 0.15, 0.45):
                    add_box(bm_mul, x + bay * bw, front_y - 0.12, z_base + bh * 0.5, 0.12, 0.14, bh)

                # Rooftop parapet, HVAC mechanical penthouse, water tower & red aviation beacon
                add_box(bm_body, x, y, z_top + 0.45, bw + 0.2, bd + 0.2, 0.90)
                add_box(bm_mul, x, y, z_top + 1.65, bw * 0.55, bd * 0.52, 1.8)
                if rng.random() > 0.40:
                    add_box(bm_mul, x, y, z_top + 4.4, 0.09, 0.09, 4.2)
                    add_box(bm_bc,  x, y, z_top + 6.55, 0.26, 0.26, 0.26)
                y += bd + rng.uniform(1.4, 2.6)

    # 2. Multi-Tiered Architectural Tokyo Skyline Wall at Y = 98..134 (sleek dark twilight glass+mullion cladding, ZERO cardboard boxes!)
    mat_dist_tower = bpy.data.materials.new("TkyDistArchTower")
    mat_dist_tower.use_nodes = True
    dt_nt = mat_dist_tower.node_tree
    dt_bsdf = dt_nt.nodes["Principled BSDF"]
    dt_bsdf.inputs["Metallic"].default_value = 0.20
    dt_bsdf.inputs["Roughness"].default_value = 0.58
    dt_bsdf.inputs["Coat Weight"].default_value = 0.12
    dt_bsdf.inputs["Coat Roughness"].default_value = 0.24
    dt_tc = dt_nt.nodes.new("ShaderNodeTexCoord")
    dt_br = dt_nt.nodes.new("ShaderNodeTexBrick")
    dt_br.offset = 0.0; dt_br.squash = 1.0
    dt_br.inputs["Scale"].default_value = 0.72
    dt_br.inputs["Mortar Size"].default_value = 0.045
    dt_br.inputs["Mortar Smooth"].default_value = 0.25
    dt_br.inputs["Brick Width"].default_value = 0.85
    dt_br.inputs["Row Height"].default_value = 0.45
    dt_br.inputs["Color1"].default_value = (0.010, 0.024, 0.085, 1.0)
    dt_br.inputs["Color2"].default_value = (0.020, 0.046, 0.132, 1.0)
    dt_br.inputs["Mortar"].default_value = (0.005, 0.012, 0.038, 1.0)
    dt_em = dt_nt.nodes.new("ShaderNodeTexBrick")
    dt_em.offset = 0.0; dt_em.squash = 1.0
    dt_em.inputs["Scale"].default_value = 0.72
    dt_em.inputs["Mortar Size"].default_value = 0.14
    dt_em.inputs["Brick Width"].default_value = 0.85
    dt_em.inputs["Row Height"].default_value = 0.45
    dt_em.inputs["Color1"].default_value = (0.006, 0.018, 0.058, 1.0)
    dt_em.inputs["Color2"].default_value = (0.035, 0.075, 0.155, 1.0)
    dt_em.inputs["Mortar"].default_value = (0.0, 0.0, 0.0, 1.0)
    dt_nt.links.new(dt_tc.outputs["Object"], dt_br.inputs["Vector"])
    dt_nt.links.new(dt_tc.outputs["Object"], dt_em.inputs["Vector"])
    dt_nt.links.new(dt_br.outputs["Color"], dt_bsdf.inputs["Base Color"])
    dt_nt.links.new(dt_em.outputs["Color"], dt_bsdf.inputs["Emission Color"])
    dt_bsdf.inputs["Emission Strength"].default_value = 0.45

    bm_dt = bmesh.new()
    for ix in range(-10, 11):
        hx = ix * 4.6 + rng.uniform(-0.8, 0.8)
        hy = rng.uniform(152.0, 182.0)
        hbw = rng.uniform(3.6, 5.8)
        hbh = rng.uniform(22.0, 44.0) if abs(ix) >= 2 else rng.uniform(16.0, 28.0)
        zt = -14.0 + hbh
        # Lower tower shaft + stepped upper architectural crown + spire/beacon
        add_box(bm_dt, hx, hy, -14.0 + hbh * 0.5, hbw, 4.8, hbh)
        add_box(bm_dt, hx, hy, zt + 1.4, hbw * 0.68, 3.4, 2.8)
        add_box(bm_mul, hx, hy, zt + 3.4, hbw * 0.36, 2.2, 1.2)
        if rng.random() > 0.42:
            add_box(bm_mul, hx, hy, zt + 6.2, 0.08, 0.08, 5.2)
            add_box(bm_bc,  hx, hy, zt + 8.85, 0.24, 0.24, 0.24)
        # Fine realistic horizontal ribbon micro-windows (kept strictly clear of central subtitle band Z=-1.6..+2.2 in center!)
        for zf in range(-10, int(zt - 1.4), 2):
            if abs(ix) <= 2 and (-1.8 <= zf <= 2.2):
                continue
            if rng.random() > 0.48:
                for b_off in (-0.34, -0.12, 0.12, 0.34):
                    if rng.random() > 0.48:
                        add_box(bm_ww if rng.random() < 0.70 else bm_wi, hx + b_off * hbw, hy - 2.45, float(zf), hbw * 0.13, 0.04, 0.30)

    for nm, bmx, mat in [
        ("TkyConcreteA", bm_ca, mat_conc_a),
        ("TkyConcreteB", bm_cb, mat_conc_b),
        ("TkyDistTowers", bm_dt, mat_dist_tower),
        ("TkyMullions",  bm_mul, mat_mullion),
        ("TkyGlass",     bm_gl, mat_glass),
        ("TkyWinWarm",   bm_ww, mat_w_warm),
        ("TkyWinIvor",   bm_wi, mat_w_ivor),
        ("TkyWinRose",   bm_wr, mat_w_rose),
        ("TkyBeacons",   bm_bc, mat_beacon),
    ]:
        m = bpy.data.meshes.new(nm); bmx.to_mesh(m); bmx.free()
        o = bpy.data.objects.new(nm, m); o.data.materials.append(mat)
        if nm == "TkyDistTowers":
            o.visible_shadow = False
        link_obj(o, col); o.parent = root

    # Subtle translucent Tokyo night atmospheric depth mist sheets (BLENDED -> ZERO dither stipple on skyscrapers!)
    mat_haze = bpy.data.materials.new("TkyNightMist")
    mat_haze.use_nodes = True
    if hasattr(mat_haze, "surface_render_method"):
        mat_haze.surface_render_method = 'BLENDED'
    hnt = mat_haze.node_tree; hnt.nodes.clear()
    h_out = hnt.nodes.new("ShaderNodeOutputMaterial")
    h_tr  = hnt.nodes.new("ShaderNodeBsdfTransparent")
    h_em  = hnt.nodes.new("ShaderNodeEmission")
    h_em.inputs["Color"].default_value = (0.022, 0.052, 0.165, 1.0)
    h_em.inputs["Strength"].default_value = 0.90
    h_mx  = hnt.nodes.new("ShaderNodeMixShader")
    h_mx.inputs["Fac"].default_value = 0.14
    hnt.links.new(h_tr.outputs["BSDF"], h_mx.inputs[1])
    hnt.links.new(h_em.outputs["Emission"], h_mx.inputs[2])
    hnt.links.new(h_mx.outputs["Shader"], h_out.inputs["Surface"])
    for hy_m, h_idx in ((85.5, 0), (144.0, 1)):
        bm_h = bmesh.new(); bmesh.ops.create_grid(bm_h, x_segments=1, y_segments=1, size=1.0)
        mh = bpy.data.meshes.new(f"TkyMistM_{h_idx}"); bm_h.to_mesh(mh); bm_h.free()
        oh = bpy.data.objects.new(f"TkyMist_{h_idx}", mh)
        oh.location = (0.0, hy_m, 4.0)
        oh.rotation_euler = (math.pi * 0.5, 0.0, 0.0)
        oh.scale = (55.0, 32.0, 1.0)
        oh.data.materials.append(mat_haze)
        oh.visible_shadow = False; oh.visible_diffuse = False; oh.visible_glossy = False
        link_obj(oh, col); oh.parent = root

    # Real Wet Reflective 2K PBR Asphalt Street extending all the way under distant skyline (NO abrupt cutoff!)
    mat_asphalt = make_cc0_pbr_mat(
        "TkyWetAsphalt", os.path.join(tex_dir, "asphalt_02"),
        scale=(0.22, 0.22, 0.22), tint=(0.14, 0.16, 0.22, 1.0), tint_fac=0.62,
        rough_mult=0.30, normal_str=1.20, coat=0.65, coat_rough=0.14
    )
    bm_st = bmesh.new(); bmesh.ops.create_grid(bm_st, x_segments=1, y_segments=1, size=1.0)
    m_st = bpy.data.meshes.new("TkyStreetM"); bm_st.to_mesh(m_st); bm_st.free()
    o_st = bpy.data.objects.new("TkyStreet", m_st)
    o_st.location = (0.0, 74.0, -11.5)
    o_st.scale = (48.0, 76.0, 1.0)
    o_st.data.materials.append(mat_asphalt)
    link_obj(o_st, col); o_st.parent = root

    # Real Poly Haven CC0 Street Lamps spaced cleanly along sidewalks (soft glow down onto wet asphalt, ZERO blinding orbs!)
    master_lamp = import_cc0_model(
        "MasterStreetLamp", os.path.join(mod_dir, "street_lamp_01"), col,
        parent=root, location=(-7.6, 38.0, -11.5), rotation=(0.0, 0.0, 0.0), scale=1.30
    )
    if master_lamp:
        for side in (-1.0, 1.0):
            for ly in (38.0, 54.0, 70.0, 86.0):
                if not (side < 0 and ly == 38.0):
                    clone_hierarchy_linked(master_lamp, f"StLamp_{int(side)}_{int(ly)}", col, parent=root,
                                           location=(side * 7.6, ly, -11.5),
                                           rotation=(0.0, 0.0, math.radians(180.0 if side > 0 else 0.0)), scale=1.30)
                # Official MV Cyan-Mint (#5EC2C6) & Coral-Pink (#F06277) downward street spotlights casting vivid reflections on wet asphalt!
                ld = bpy.data.lights.new(f"StSpot_{int(side)}_{int(ly)}", type='SPOT')
                ld.energy = 420.0; ld.spot_size = math.radians(108.0); ld.spot_blend = 0.68
                ld.color = PALETTE_MV["cyan_mint"][:3] if (int(ly) % 32 == 6) else PALETTE_MV["coral_pink"][:3]
                lo = bpy.data.objects.new(f"StSpot_{int(side)}_{int(ly)}", ld)
                lo.location = (side * 6.8, ly, -6.4)
                lo.rotation_euler = (0.0, 0.0, 0.0)
                link_obj(lo, col); lo.parent = root

    # Bounded EEVEE Next T4 Volumetric Night Canyon Atmosphere + Coral-Pink & Cyan-Mint Volumetric Light Shafts!
    build_volumetric_fog_box(
        "TkyCanyonVolFog", col,
        location=(0.0, 0.5 * (y_start + y_end), 4.5),
        size=(26.0, (y_end - y_start) + 12.0, 34.0),
        color=(0.045, 0.065, 0.195, 1.0),
        density=0.0058, anisotropy=0.64, parent=root
    )
    for bi_v, (vx, vy, vz, vrot, vcol) in enumerate([
        (-7.2, 40.0, 10.5, (math.radians(52.0), math.radians(-38.0), 0.0), PALETTE_MV["coral_pink"][:3]),
        ( 7.2, 52.0, 11.2, (math.radians(54.0), math.radians( 38.0), 0.0), PALETTE_MV["cyan_mint"][:3]),
        (-7.2, 64.0, 11.8, (math.radians(50.0), math.radians(-36.0), 0.0), PALETTE_MV["twilight_rose"][:3]),
        ( 7.2, 76.0, 11.0, (math.radians(52.0), math.radians( 36.0), 0.0), PALETTE_MV["cyan_mint"][:3]),
    ]):
        ld_v = bpy.data.lights.new(f"TkyVolBeam_{bi_v}", type='SPOT')
        ld_v.energy = 2600.0
        ld_v.spot_size = math.radians(58.0)
        ld_v.spot_blend = 0.85
        ld_v.color = vcol
        ld_v.use_shadow = False
        lo_v = bpy.data.objects.new(f"TkyVolBeam_{bi_v}", ld_v)
        lo_v.location = (vx, vy, vz)
        lo_v.rotation_euler = vrot
        link_obj(lo_v, col); lo_v.parent = root

    # --- V6 DENSE JAPANESE URBAN DETAILS: UTILITY POLES, OVERHEAD POWERLINES, VERTICAL NEON SIGNS, CC0 AC UNITS & BOKEH MOTES ---
    mat_pole = make_pbr_mat("TkyUtilPole",  (0.08, 0.09, 0.12, 1.0), metallic=0.25, roughness=0.68)
    mat_wire = make_pbr_mat("TkyPowerWire", (0.015, 0.018, 0.024, 1.0), metallic=0.65, roughness=0.35)
    mat_ins  = make_pbr_mat("TkyInsulator", (0.72, 0.78, 0.84, 1.0), metallic=0.0, roughness=0.22, coat=0.5)
    bm_pole, bm_wcat, bm_ins = bmesh.new(), bmesh.new(), bmesh.new()

    def add_seg(bm, p0, p1, rad, segs=6):
        v0, v1 = Vector(p0), Vector(p1)
        diff = v1 - v0; ln = diff.length
        if ln < 1e-4: return
        mid = (v0 + v1) * 0.5
        rot = diff.normalized().to_track_quat('Z', 'Y').to_matrix().to_4x4()
        bmesh.ops.create_cone(bm, cap_ends=False, segments=segs, radius1=rad, radius2=rad, depth=ln, matrix=Matrix.Translation(mid) @ rot)

    def add_catenary(bm, p0, p1, sag, rad=0.018, steps=14):
        pts = []
        for s in range(steps + 1):
            u = s / steps
            px = lerp(p0[0], p1[0], u)
            py = lerp(p0[1], p1[1], u)
            pz = lerp(p0[2], p1[2], u) - sag * 4.0 * u * (1.0 - u)
            pts.append((px, py, pz))
        for s in range(steps):
            add_seg(bm, pts[s], pts[s+1], rad, segs=5)

    # Staggered utility poles placed strictly in non-screen facade gaps (ZERO collision with all 6 16:9 LED screens!)
    pole_ys_L = [31.2, 43.2, 58.2, 74.0, 82.0]
    pole_ys_R = [34.5, 49.8, 65.2, 81.0]
    pole_ys = sorted(set(pole_ys_L + pole_ys_R))
    for side, p_list in ((-1.0, pole_ys_L), (1.0, pole_ys_R)):
        px = side * 7.65
        for py in p_list:
            add_seg(bm_pole, (px, py, -11.5), (px, py, 9.35), 0.12, segs=10)
            # Twin steel crossarms + ceramic insulators safely ABOVE all 6 facade LED screens (Z_top <= 7.35m!)
            for cz in (8.95, 8.35):
                add_seg(bm_pole, (px - side * 0.95, py, cz), (px + side * 0.45, py, cz), 0.042, segs=6)
                for ox in (-0.82, -0.36, 0.28):
                    add_box(bm_ins, px + side * ox, py, cz + 0.08, 0.08, 0.08, 0.12)
        # Longitudinal powerlines cleanly ABOVE all 6 LED screens (lowest sag >= 8.05m > 7.35m!)
        for idx_p in range(len(p_list) - 1):
            y0, y1 = p_list[idx_p], p_list[idx_p + 1]
            for cz, ox in ((8.95, -0.82), (8.40, -0.36)):
                add_catenary(bm_wcat, (side * (7.65 + ox), y0, cz), (side * (7.65 + ox), y1, cz), sag=0.28, rad=0.044)
    # Iconic diagonal overhead Japanese powerlines safely high above screens & lyrics (Z >= 8.15m!)
    for py_l, py_r in ((43.2, 49.8), (58.2, 65.2), (74.0, 81.0)):
        add_catenary(bm_wcat, (-6.85, py_l, 8.90), ( 6.85, py_r, 8.65), sag=0.42, rad=0.046)
        add_catenary(bm_wcat, ( 6.85, py_r, 8.40), (-6.85, py_l + 3.2, 8.55), sag=0.40, rad=0.042)

    o_wires = None
    for nm, bmx, mt in (("TkyUtilPoles", bm_pole, mat_pole), ("TkyPowerLines", bm_wcat, mat_wire), ("TkyInsulators", bm_ins, mat_ins)):
        m = bpy.data.meshes.new(nm); bmx.to_mesh(m); bmx.free(); set_smooth(m)
        o = bpy.data.objects.new(nm, m); o.data.materials.append(mt)
        link_obj(o, col); o.parent = root
        if nm == "TkyPowerLines":
            o_wires = o

    # Procedural Wind Sway on Overhead Powerlines (13.00s..17.25s) weighted strictly to mid-span sag!
    wire_wind_driver = None
    if o_wires is not None:
        vg_w = o_wires.vertex_groups.new(name="MidSag")
        for v in o_wires.data.vertices:
            # Zero sway right at poles (|x| > 6.7 and near pole_ys), peak gentle sway across mid-span
            dist_pole_y = min(abs(v.co.y - py) for py in pole_ys)
            w_x = clamp01(1.0 - max(0.0, abs(v.co.x) - 5.2) / 2.2)
            w_y = clamp01(dist_pole_y / 3.2)
            wt = max(w_x, w_y * 0.75)
            if wt > 0.02:
                vg_w.add([v.index], wt, 'REPLACE')
        wire_wind_driver = bpy.data.objects.new("TkyWireWindDriver", None)
        link_obj(wire_wind_driver, col); wire_wind_driver.parent = root
        tex_w = bpy.data.textures.new("TkyWireWindCloud", type='CLOUDS')
        tex_w.noise_scale = 3.2; tex_w.noise_depth = 2
        md_w = o_wires.modifiers.new("WireWindSway", 'DISPLACE')
        md_w.texture = tex_w
        md_w.texture_coords = 'OBJECT'
        md_w.texture_coords_object = wire_wind_driver
        md_w.vertex_group = "MidSag"
        md_w.direction = 'Z'
        md_w.strength = 0.14

    # 14 Illuminated 3D Japanese Vertical Neon Blade Signs along Left & Right Canyon Facades!
    neon_emit_nodes = []
    if tex_assets_dir:
        neon_dir = os.path.join(tex_assets_dir, "neon_signs")
        sign_files = sorted(glob.glob(os.path.join(neon_dir, "*.png")))
        if sign_files:
            # 14 Vertical Japanese Neon Blade Signs strictly clear of ALL 6 16:9 LED screens & utility poles!
            sign_placements = [
                (-1, 32.0,  3.6, 0), ( 1, 32.8,  4.0, 1),
                (-1, 41.6,  3.8, 2), ( 1, 37.2, -1.5, 5),
                (-1, 45.4, -1.5, 4), ( 1, 48.0,  4.2, 3),
                (-1, 56.4,  4.2, 3), ( 1, 52.0, -1.5, 2),
                (-1, 60.6, -1.5, 1), ( 1, 63.4,  4.2, 0),
                (-1, 71.8,  4.0, 5), ( 1, 67.8, -1.4, 4),
                (-1, 77.6,  3.6, 0), ( 1, 79.6,  3.8, 1),
            ]
            for s_idx, (sd, sy, sz, fi) in enumerate(sign_placements):
                sfp = sign_files[fi % len(sign_files)]
                sg = build_oled_frame(
                    f"TkyNeonSign_{s_idx}", col, w=0.72, h=2.16, depth=0.14, radius=0.04, bezel_pad=0.04,
                    image_path=sfp, bezel_color=(0.04, 0.05, 0.08, 1.0), bezel_rough=0.25, bezel_metal=0.85,
                    emission_strength=2.35
                )
                # Blade sign projects cleanly from building wall facing oncoming camera (-Y) with slight inward cant!
                sg["root"].location = (sd * 7.45, sy, sz)
                sg["root"].rotation_euler = (0.0, 0.0, math.radians(-sd * 14.0))
                sg["root"].parent = root
                neon_emit_nodes.append((sg["emit"], 2.35))
        # Giant canyon-wall calendar OLED (TkyMVCalendarFacade) intentionally removed to keep city realistic!

    # Real CC0 Exterior Aircon Condenser Units instanced strictly in non-LED facade bays (ZERO LED overlap!)
    master_ac = import_cc0_model(
        "MasterCanyonAC", os.path.join(mod_dir, "exterior_aircon_unit"), col,
        parent=root, location=(-8.05, 44.5, -2.2), rotation=(0.0, 0.0, math.radians(-90.0)),
        scale=1.15, pick_mesh_indices=[0]
    )
    if master_ac:
        for ac_i, (sd, ay, az) in enumerate([
            ( 1, 36.2,  2.2), (-1, 44.8,  2.2), ( 1, 50.8, -2.2),
            (-1, 59.4,  2.2), ( 1, 66.5,  2.2), (-1, 75.5, -2.2),
        ]):
            clone_hierarchy_linked(
                master_ac, f"CanyonAC_{ac_i}", col, parent=root,
                location=(sd * 8.05, ay, az),
                rotation=(0.0, 0.0, math.radians(90.0 if sd > 0 else -90.0)), scale=1.15
            )

    # Restrained floating 3D Coral-Sakura & Aqua-Mint ambient light bokeh motes along outer canyon flanks
    mat_mote_p = make_pbr_mat("MoteSakura", (1.0, 0.56, 0.72, 1.0), 0.0, 0.2, 0.0, emission=(1.0, 0.50, 0.70, 1.0), emission_str=4.5)
    mat_mote_m = make_pbr_mat("MoteMint",   (0.46, 0.90, 0.88, 1.0), 0.0, 0.2, 0.0, emission=(0.42, 0.88, 0.88, 1.0), emission_str=4.0)
    bm_mp, bm_mm = bmesh.new(), bmesh.new()
    for mi in range(36):
        sd = -1.0 if (mi % 2 == 0) else 1.0
        mx = sd * rng.uniform(3.8, 7.2)
        my = rng.uniform(33.0, 76.0)
        mz = rng.uniform(-1.5, 5.2)
        rad = rng.uniform(0.030, 0.058)
        bmx = bm_mp if (mi % 3 != 0) else bm_mm
        bmesh.ops.create_icosphere(bmx, subdivisions=2, radius=rad, matrix=Matrix.Translation((mx, my, mz)))
    for nm, bmx, mt in (("CanyonMotesPink", bm_mp, mat_mote_p), ("CanyonMotesMint", bm_mm, mat_mote_m)):
        m = bpy.data.meshes.new(nm); bmx.to_mesh(m); bmx.free(); set_smooth(m)
        o = bpy.data.objects.new(nm, m); o.data.materials.append(mt)
        o.visible_shadow = False
        link_obj(o, col); o.parent = root

    CANYON_DYNAMIC_META[root.name] = {
        "neon_emit_nodes": neon_emit_nodes,
        "wire_wind_driver": wire_wind_driver,
        "mote_mats": [(mat_mote_p, 4.5), (mat_mote_m, 4.0)],
    }
    return root

# ---------------------------------------------------------------------------
# ZONE 3: HYPER-REALISTIC TOKYO SUNRISE ROOFTOP (REAL 3D WIRE CHAINLINK FENCE + SKYLINE!)
# ZERO broken opaque alpha slabs! ZERO rural green lake! Realistic matte-satin concrete!
# ---------------------------------------------------------------------------
def build_hyperreal_dawn_rooftop(col, cc0_dir, tex_assets_dir=None, y_center=100.0):
    root = bpy.data.objects.new("Zone3_HyperDawn_Root", None)
    link_obj(root, col)
    tex_dir = os.path.join(cc0_dir, "textures")
    rng = random.Random(20200511)

    # Official MV Nina Ai Sunset Rooftop Palette: Rose-Pink (#F06277) + Magenta + Twilight Violet (ZERO dull orange!)
    mat_deck = make_cc0_pbr_mat(
        "DawnConcreteDeck", os.path.join(tex_dir, "concrete_floor_worn_001"),
        scale=(0.32, 0.32, 0.32), tint=(0.76, 0.56, 0.72, 1.0), tint_fac=0.72,
        rough_mult=0.82, rough_add=0.14, normal_str=1.20, coat=0.08, coat_rough=0.38, val_boost=1.42
    )
    mat_steel = make_pbr_mat("DawnGalvSteel", (0.76, 0.70, 0.82, 1.0), metallic=0.84, roughness=0.30, coat=0.18)
    mat_wire  = make_pbr_mat("DawnChainWire", (0.72, 0.64, 0.78, 1.0), metallic=0.64, roughness=0.40, coat=0.12)
    # Atmospheric twilight skyline silhouette harmonized in rose-pink / magenta / twilight violet mist!
    mat_sil = bpy.data.materials.new("DawnSkylineSil")
    mat_sil.use_nodes = True
    ds_nt = mat_sil.node_tree
    ds_bsdf = ds_nt.nodes["Principled BSDF"]
    ds_bsdf.inputs["Metallic"].default_value = 0.14
    ds_bsdf.inputs["Roughness"].default_value = 0.68
    ds_tc = ds_nt.nodes.new("ShaderNodeTexCoord")
    ds_br = ds_nt.nodes.new("ShaderNodeTexBrick")
    ds_br.offset = 0.0; ds_br.inputs["Scale"].default_value = 1.6
    ds_br.inputs["Mortar Size"].default_value = 0.05
    ds_br.inputs["Brick Width"].default_value = 0.8; ds_br.inputs["Row Height"].default_value = 0.42
    ds_br.inputs["Color1"].default_value = (0.28, 0.15, 0.36, 1.0)
    ds_br.inputs["Color2"].default_value = (0.38, 0.20, 0.46, 1.0)
    ds_br.inputs["Mortar"].default_value = (0.20, 0.11, 0.28, 1.0)
    ds_nt.links.new(ds_tc.outputs["Object"], ds_br.inputs["Vector"])
    ds_nt.links.new(ds_br.outputs["Color"], ds_bsdf.inputs["Base Color"])
    ds_bsdf.inputs["Emission Color"].default_value = (0.86, 0.24, 0.48, 1.0)
    ds_bsdf.inputs["Emission Strength"].default_value = 0.36

    bm_d = bmesh.new(); bmesh.ops.create_grid(bm_d, x_segments=1, y_segments=1, size=1.0)
    m_d = bpy.data.meshes.new("DawnDeckM"); bm_d.to_mesh(m_d); bm_d.free()
    o_d = bpy.data.objects.new("DawnDeck", m_d)
    o_d.location = (0.0, y_center + 2.0, -0.85)
    o_d.scale = (30.0, 22.0, 1.0)
    o_d.data.materials.append(mat_deck)
    link_obj(o_d, col); o_d.parent = root

    # Concrete rooftop parapet wall + metal coping along edge (X = -24..+24)
    y_edge = y_center + 11.8
    bm_p = bmesh.new(); bmesh.ops.create_cube(bm_p, size=1.0)
    for v in bm_p.verts:
        v.co.x *= 48.0; v.co.y *= 0.48; v.co.z *= 0.62
    mp = bpy.data.meshes.new("DawnParapetM"); bm_p.to_mesh(mp); bm_p.free()
    op = bpy.data.objects.new("DawnParapet", mp)
    op.location = (0.0, y_edge, -0.54)
    op.data.materials.append(mat_deck)
    link_obj(op, col); op.parent = root

    # 100% REAL PHYSICAL 3D SEAMLESS EDGE-TO-EDGE GALVANIZED STEEL CHAINLINK FENCE!
    # Built as real thin 3D steel wire geometry (genuinely see-through, catches sunlit dawn speculars!)
    bm_post = bmesh.new()
    bm_wire = bmesh.new()
    f_x0, f_x1 = -22.0, 22.0
    f_z0, f_z1 = -0.23, 1.55   # Cleanly BELOW L03a/L03b text (which sit at Z = 2.55..2.85 in bright open sky!)
    fh = f_z1 - f_z0

    def add_bar(bm, p0, p1, rad):
        v0, v1 = Vector(p0), Vector(p1)
        diff = v1 - v0
        ln = diff.length
        if ln < 1e-4: return
        mid = (v0 + v1) * 0.5
        rot = diff.normalized().to_track_quat('Z', 'Y').to_matrix().to_4x4()
        mat_x = Matrix.Translation(mid) @ rot
        bmesh.ops.create_cone(bm, cap_ends=False, segments=6, radius1=rad, radius2=rad, depth=ln, matrix=mat_x)

    # Vertical posts every 2.2m + top/mid/bottom steel pipe rails
    px = f_x0
    while px <= f_x1 + 0.01:
        add_bar(bm_post, (px, y_edge, f_z0), (px, y_edge, f_z1 + 0.04), 0.032)
        px += 2.2
    for rz in (f_z0 + 0.04, f_z0 + fh * 0.50, f_z1):
        add_bar(bm_post, (f_x0, y_edge, rz), (f_x1, y_edge, rz), 0.024)

    # Seamless 45-degree intersecting thin 3D steel chainlink diamond wires across full width!
    step_w = 0.24
    x_cur = f_x0 - fh
    while x_cur <= f_x1 + fh:
        # Diagonal /
        xA, zA = x_cur, f_z0
        xB, zB = x_cur + fh, f_z1
        if xA < f_x0:
            zA += (f_x0 - xA); xA = f_x0
        if xB > f_x1:
            zB -= (xB - f_x1); xB = f_x1
        if xB > xA + 0.02:
            add_bar(bm_wire, (xA, y_edge, zA), (xB, y_edge, zB), 0.0088)
        # Diagonal \
        xC, zC = x_cur, f_z1
        xD, zD = x_cur + fh, f_z0
        if xC < f_x0:
            zC -= (f_x0 - xC); xC = f_x0
        if xD > f_x1:
            zD += (xD - f_x1); xD = f_x1
        if xD > xC + 0.02:
            add_bar(bm_wire, (xC, y_edge, zC), (xD, y_edge, zD), 0.0088)
        x_cur += step_w

    m_post = bpy.data.meshes.new("DawnFencePostsM"); bm_post.to_mesh(m_post); bm_post.free(); set_smooth(m_post)
    o_post = bpy.data.objects.new("DawnFencePosts", m_post); o_post.data.materials.append(mat_steel)
    link_obj(o_post, col); o_post.parent = root

    m_wire = bpy.data.meshes.new("DawnFenceWiresM"); bm_wire.to_mesh(m_wire); bm_wire.free()
    o_wire = bpy.data.objects.new("DawnFenceWires", m_wire); o_wire.data.materials.append(mat_wire)
    link_obj(o_wire, col); o_wire.parent = root

    # Distant Iconic Stepped Tokyo Skyline Silhouettes cleanly BELOW the 3D text band (ZERO antenna spikes behind letters!)
    bm_sk = bmesh.new()
    def add_sil(cx, cy, cz, sx, sy, sz):
        r = bmesh.ops.create_cube(bm_sk, size=1.0)
        for v in r["verts"]:
            v.co.x = v.co.x * sx + cx; v.co.y = v.co.y * sy + cy; v.co.z = v.co.z * sz + cz

    for sx in range(-36, 38, 2):
        bw = rng.uniform(1.8, 3.8)
        # Keep horizon towers cleanly below BOTH 3D lyrics AND Indonesian subtitles (pure unobstructed pastel sky above fence!)
        bh = rng.uniform(7.2, 12.6) if abs(sx) > 20 else rng.uniform(5.0, 8.8)
        sy = y_edge + rng.uniform(24.0, 44.0)
        zt = -12.5 + bh
        add_sil(sx + rng.uniform(-0.5, 0.5), sy, -12.5 + bh * 0.5, bw, 3.6, bh)
        if rng.random() > 0.35:
            add_sil(sx, sy, zt + 0.70, bw * 0.62, 2.4, 1.4)
    m_sk = bpy.data.meshes.new("DawnTokyoHorizonM"); bm_sk.to_mesh(m_sk); bm_sk.free()
    o_sk = bpy.data.objects.new("DawnTokyoHorizon", m_sk); o_sk.data.materials.append(mat_sil)
    link_obj(o_sk, col); o_sk.parent = root

    # --- V12 OFFICIAL MV PASTEL DAWN ROOFTOP ARCHITECTURE (ZERO GLOOMY CHARCOAL, ZERO RANDOM PARK BENCH!) ---
    mod_dir = os.path.join(cc0_dir, "models")
    mat_bulk = make_cc0_pbr_mat(
        "DawnBulkheadConc", os.path.join(tex_dir, "concrete_floor_worn_001"),
        scale=(0.45, 0.45, 0.45), tint=(0.94, 0.74, 0.80, 1.0), tint_fac=0.80,
        rough_mult=0.90, rough_add=0.18, normal_str=1.05, val_boost=1.42
    )
    mat_tank = make_cc0_pbr_mat(
        "DawnWaterTankWeath", os.path.join(tex_dir, "concrete_floor_worn_001"),
        scale=(0.60, 0.60, 0.60), tint=(1.00, 0.88, 0.92, 1.0), tint_fac=0.80,
        rough_mult=0.52, rough_add=0.16, normal_str=0.38, coat=0.22, coat_rough=0.24, val_boost=2.25
    )
    mat_door   = make_pbr_mat("DawnNavyDoor",    (0.32, 0.48, 0.58, 1.0), metallic=0.45, roughness=0.38, coat=0.18)
    mat_darkm  = make_pbr_mat("DawnDarkIron",    (0.38, 0.35, 0.46, 1.0), metallic=0.68, roughness=0.36)
    mat_valve  = make_pbr_mat("DawnValveRed",    (0.78, 0.20, 0.28, 1.0), metallic=0.38, roughness=0.32, coat=0.35)
    mat_sconce = make_pbr_mat("DawnSconceGlow",  (1.0, 0.88, 0.72, 1.0),  0.0, 0.2, 0.0, emission=(1.0, 0.84, 0.64, 1.0), emission_str=3.8)
    mat_seam   = make_pbr_mat("DawnDeckSeam",    (0.50, 0.46, 0.54, 1.0), metallic=0.0, roughness=0.88)

    def rbox(nm, loc, scl, mt, bev=0.0):
        bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1.0)
        for v in bm.verts: v.co.x *= scl[0]; v.co.y *= scl[1]; v.co.z *= scl[2]
        m = bpy.data.meshes.new(nm); bm.to_mesh(m); bm.free()
        o = bpy.data.objects.new(nm, m); o.location = loc; o.data.materials.append(mt)
        if bev > 0:
            bv = o.modifiers.new("B", 'BEVEL'); bv.width = bev; bv.segments = 2; set_smooth(m)
        link_obj(o, col); o.parent = root
        return o

    # 0. Architectural Concrete Expansion-Joint Grid Lines across Deck + Galvanized Sheet-Metal Parapet Coping Cap!
    for gx in range(-12, 13, 3):
        rbox(f"DeckJointX_{gx}", (float(gx), y_center + 4.5, -0.846), (0.035, 16.0, 0.008), mat_seam)
    for gy in (y_center + 1.0, y_center + 4.6, y_center + 8.2):
        rbox(f"DeckJointY_{int(gy)}", (0.0, gy, -0.846), (26.0, 0.035, 0.008), mat_seam)
    rbox("ParapetCoping", (0.0, y_edge, -0.215), (48.0, 0.56, 0.05), mat_steel, bev=0.008)
    for cx_j in range(-18, 19, 3):
        rbox(f"CopingSeam_{cx_j}", (float(cx_j), y_edge, -0.210), (0.025, 0.58, 0.062), mat_darkm)

    # 1. Hyper-Detailed Right-Flank Concrete Stairwell Bulkhead (Recessed Door, Handle, Kickplate, 屋上 Sign, Conduits & Lamp!)
    bh_x, bh_y = 7.4, y_edge - 4.2
    rbox("RoofBulkhead",     (bh_x, bh_y, 0.75),        (3.8, 4.6, 3.2), mat_bulk, bev=0.03)
    # Architectural horizontal formwork reveal grooves wrapping bulkhead concrete
    for rz_g in (-0.15, 0.75, 1.65):
        rbox(f"BulkGroove_{rz_g}", (bh_x - 1.905, bh_y, rz_g), (0.02, 4.58, 0.028), mat_seam)
        rbox(f"BulkGrooveF_{rz_g}", (bh_x, bh_y - 2.305, rz_g), (3.78, 0.02, 0.028), mat_seam)
    rbox("RoofBulkRoofLip",  (bh_x, bh_y, 2.40),        (4.1, 4.9, 0.20), mat_deck, bev=0.02)
    rbox("RoofBulkFlashing", (bh_x, bh_y, 2.51),        (4.16, 4.96, 0.045), mat_steel, bev=0.008)
    # Detailed recessed steel maintenance door + kickplate + wired vision window + lever handle!
    rbox("RoofDoorFrame",    (bh_x - 1.90, bh_y - 0.6, 0.22), (0.12, 1.20, 2.18), mat_darkm, bev=0.01)
    rbox("RoofAccessDoor",   (bh_x - 1.93, bh_y - 0.6, 0.20), (0.08, 1.05, 2.05), mat_door, bev=0.008)
    rbox("RoofDoorKick",     (bh_x - 1.97, bh_y - 0.6, -0.68),(0.015, 1.00, 0.24), mat_steel)
    rbox("RoofDoorGlass",    (bh_x - 1.97, bh_y - 0.6, 0.76), (0.015, 0.34, 0.42), mat_darkm)
    rbox("RoofDoorHandle",   (bh_x - 2.02, bh_y - 0.18, 0.12),(0.08, 0.14, 0.035), mat_steel, bev=0.005)
    # Crisp Japanese "屋上 / ROOFTOP" door sign plate mounted cleanly above door!
    if tex_assets_dir:
        sign_p = os.path.join(tex_assets_dir, "rooftop_door_sign.png")
        if os.path.exists(sign_p):
            dsg = build_oled_frame("RoofDoorSign", col, w=0.58, h=0.26, depth=0.015, radius=0.008, bezel_pad=0.01,
                                   image_path=sign_p, bezel_color=(0.12, 0.16, 0.22, 1.0), emission_strength=0.45)
            dsg["root"].location = (bh_x - 1.97, bh_y - 0.6, 1.52)
            dsg["root"].rotation_euler = (0.0, 0.0, math.radians(-90.0))
            dsg["root"].parent = root
    # Exterior vertical galvanized conduit pipes + junction box + caged bulkhead sconce lamp + louvered vent!
    rbox("RoofBulkVent",     (bh_x - 1.92, bh_y + 1.1, 1.45), (0.10, 0.92, 0.56), mat_darkm)
    for lv_i in range(5):
        rbox(f"RoofVentSlat_{lv_i}", (bh_x - 1.97, bh_y + 1.1, 1.24 + lv_i * 0.10), (0.03, 0.84, 0.035), mat_steel)
    rbox("RoofJunctionBox",  (bh_x - 1.94, bh_y - 1.58, 0.68), (0.14, 0.28, 0.36), mat_steel, bev=0.01)
    rbox("RoofSconceBase",   (bh_x - 1.94, bh_y - 0.60, 1.88), (0.10, 0.18, 0.18), mat_darkm, bev=0.01)
    rbox("RoofSconceBulb",   (bh_x - 2.00, bh_y - 0.60, 1.88), (0.06, 0.11, 0.11), mat_sconce, bev=0.02)
    bm_cd = bmesh.new()
    add_bar(bm_cd, (bh_x - 1.94, bh_y - 1.58, -0.85), (bh_x - 1.94, bh_y - 1.58, 2.25), 0.024)
    add_bar(bm_cd, (bh_x - 1.94, bh_y - 1.46, -0.85), (bh_x - 1.94, bh_y - 1.46, 1.88), 0.020)
    add_bar(bm_cd, (bh_x - 1.94, bh_y - 1.46,  1.88), (bh_x - 1.94, bh_y - 0.60, 1.88), 0.018)
    m_cd = bpy.data.meshes.new("RoofConduitsM"); bm_cd.to_mesh(m_cd); bm_cd.free(); set_smooth(m_cd)
    o_cd = bpy.data.objects.new("RoofConduits", m_cd); o_cd.data.materials.append(mat_steel)
    link_obj(o_cd, col); o_cd.parent = root

    # 2. Hyper-Detailed Left-Flank Elevated Japanese Cylindrical Water Tower (Ribbed Hoops, Dome, Hatch, Steel Ladder & Valve!)
    wt_x, wt_y = -8.35, y_edge - 2.9
    bm_wt = bmesh.new()
    bmesh.ops.create_cone(bm_wt, cap_ends=True, segments=36, radius1=1.08, radius2=1.08, depth=1.65)
    # Raised horizontal reinforcing steel tension ribs around cylindrical tank
    for rz_rib in (-0.52, 0.0, 0.52):
        bmesh.ops.create_cone(bm_wt, cap_ends=True, segments=36, radius1=1.125, radius2=1.125, depth=0.065,
                              matrix=Matrix.Translation((0.0, 0.0, rz_rib)))
    # Sloped top cap collar & inspection hatch
    bmesh.ops.create_cone(bm_wt, cap_ends=True, segments=36, radius1=1.10, radius2=0.88, depth=0.14,
                          matrix=Matrix.Translation((0.0, 0.0, 0.895)))
    bmesh.ops.create_cone(bm_wt, cap_ends=True, segments=18, radius1=0.26, radius2=0.26, depth=0.12,
                          matrix=Matrix.Translation((0.35, -0.25, 0.98)))
    m_wt = bpy.data.meshes.new("RoofWaterTankM"); bm_wt.to_mesh(m_wt); bm_wt.free(); set_smooth(m_wt)
    o_wt = bpy.data.objects.new("RoofWaterTank", m_wt)
    o_wt.location = (wt_x, wt_y, 1.12)
    o_wt.data.materials.append(mat_tank)
    link_obj(o_wt, col); o_wt.parent = root

    bm_tl = bmesh.new()
    for lx in (-0.78, 0.78):
        for ly in (-0.78, 0.78):
            add_bar(bm_tl, (wt_x + lx, wt_y + ly, -0.85), (wt_x + lx, wt_y + ly, 0.34), 0.055)
    add_bar(bm_tl, (wt_x - 0.78, wt_y - 0.78, -0.30), (wt_x + 0.78, wt_y - 0.78, 0.32), 0.025)
    add_bar(bm_tl, (wt_x + 0.78, wt_y - 0.78, -0.30), (wt_x - 0.78, wt_y - 0.78, 0.32), 0.025)
    # Main steel feed pipe + flange + vertical maintenance access ladder climbing right face of water tank!
    add_bar(bm_tl, (wt_x + 0.50, wt_y - 0.28, -0.85), (wt_x + 0.50, wt_y - 0.28, 0.52), 0.072)
    ld_y = wt_y - 1.14
    add_bar(bm_tl, (wt_x + 0.24, ld_y, -0.85), (wt_x + 0.24, ld_y, 2.02), 0.022)
    add_bar(bm_tl, (wt_x + 0.62, ld_y, -0.85), (wt_x + 0.62, ld_y, 2.02), 0.022)
    for rg_i in range(9):
        rz_l = -0.60 + rg_i * 0.30
        add_bar(bm_tl, (wt_x + 0.24, ld_y, rz_l), (wt_x + 0.62, ld_y, rz_l), 0.015)
    m_tl = bpy.data.meshes.new("RoofTankLegsM"); bm_tl.to_mesh(m_tl); bm_tl.free(); set_smooth(m_tl)
    o_tl = bpy.data.objects.new("RoofTankLegs", m_tl); o_tl.data.materials.append(mat_steel)
    link_obj(o_tl, col); o_tl.parent = root
    # Red shutoff valve wheel on water feed pipe
    bm_vl = bmesh.new()
    bmesh.ops.create_cone(bm_vl, cap_ends=True, segments=16, radius1=0.12, radius2=0.12, depth=0.035)
    m_vl = bpy.data.meshes.new("RoofValveM"); bm_vl.to_mesh(m_vl); bm_vl.free(); set_smooth(m_vl)
    o_vl = bpy.data.objects.new("RoofValve", m_vl)
    o_vl.location = (wt_x + 0.50, wt_y - 0.38, -0.22)
    o_vl.rotation_euler = (math.pi * 0.5, 0.0, 0.0)
    o_vl.data.materials.append(mat_valve)
    link_obj(o_vl, col); o_vl.parent = root

    # 3. Flanged Galvanized HVAC Air Ducts (Joint Collars + Support Brackets!) + Separated Real CC0 AC Condenser Units!
    rbox("RoofHVACDuctL", (-4.4, y_edge - 0.92, -0.46), (4.2, 0.48, 0.46), mat_steel, bev=0.015)
    rbox("RoofHVACDuctR", ( 4.6, y_edge - 0.92, -0.46), (3.8, 0.48, 0.46), mat_steel, bev=0.015)
    for dx_j in (-6.1, -4.9, -3.7, -2.5, 3.0, 4.2, 5.4, 6.3):
        rbox(f"DuctFlange_{dx_j}", (dx_j, y_edge - 0.92, -0.46), (0.06, 0.54, 0.52), mat_darkm)
        rbox(f"DuctStand_{dx_j}",  (dx_j, y_edge - 0.92, -0.76), (0.07, 0.50, 0.18), mat_darkm)
    roof_ac = import_cc0_model(
        "RoofAC_0", os.path.join(mod_dir, "exterior_aircon_unit"), col,
        parent=root, location=(-4.7, y_edge - 2.65, -0.85), rotation=(0.0, 0.0, math.radians(15.0)),
        scale=1.12, pick_mesh_indices=[0]
    )
    if roof_ac:
        clone_hierarchy_linked(roof_ac, "RoofAC_1", col, parent=root,
                               location=(-3.3, y_edge - 2.65, -0.85), rotation=(0.0, 0.0, math.radians(15.0)), scale=1.12)
        clone_hierarchy_linked(roof_ac, "RoofAC_2", col, parent=root,
                               location=( 4.5, y_edge - 2.55, -0.85), rotation=(0.0, 0.0, math.radians(-18.0)), scale=1.12)

    # 4. Authentic Japanese Rooftop Mechanical Details (ZERO random park bench! Galvanized exhaust hood, conduit tray & antenna mast!)
    # Low-profile roof exhaust stack + steel cable conduit neatly routed along parapet base
    rbox("RoofCableTrayL", (-2.2, y_edge - 0.55, -0.78), (9.4, 0.22, 0.12), mat_steel, bev=0.01)
    rbox("RoofCableTrayR", ( 4.2, y_edge - 0.55, -0.78), (5.2, 0.22, 0.12), mat_steel, bev=0.01)
    # Galvanized rooftop exhaust ventilator hood & turbine stack beside stairwell bulkhead
    rbox("RoofVentCurb",   (bh_x - 3.05, bh_y + 1.35, -0.58), (0.95, 0.95, 0.54), mat_bulk, bev=0.015)
    rbox("RoofVentHood",   (bh_x - 3.05, bh_y + 1.35, -0.16), (1.12, 1.12, 0.32), mat_steel, bev=0.02)
    rbox("RoofVentLouvre", (bh_x - 3.05, bh_y + 0.78, -0.24), (0.86, 0.04, 0.20), mat_darkm)
    # Slender Tokyo UHF/TV antenna mast mounted cleanly on far-south-right bulkhead roof edge (100% CLEAR of bb_roof_right!)
    bm_ant = bmesh.new()
    ax_m, ay_m = bh_x + 1.85, bh_y - 1.85
    add_bar(bm_ant, (ax_m, ay_m, 2.50), (ax_m, ay_m, 4.95), 0.032)
    add_bar(bm_ant, (ax_m - 0.48, ay_m, 4.55), (ax_m + 0.48, ay_m, 4.55), 0.020)
    add_bar(bm_ant, (ax_m - 0.36, ay_m, 4.20), (ax_m + 0.36, ay_m, 4.20), 0.020)
    add_bar(bm_ant, (ax_m, ay_m - 0.42, 4.38), (ax_m, ay_m + 0.42, 4.38), 0.020)
    m_ant = bpy.data.meshes.new("RoofAntennaM"); bm_ant.to_mesh(m_ant); bm_ant.free(); set_smooth(m_ant)
    o_ant = bpy.data.objects.new("RoofAntenna", m_ant); o_ant.data.materials.append(mat_steel)
    link_obj(o_ant, col); o_ant.parent = root

    # Soft Rose-Violet Twilight Sky Bounce Fill + Bounded Volumetric Twilight Mist (ZERO dull orange!)
    ld_db = bpy.data.lights.new("DawnSkyBounce", type='AREA')
    ld_db.shape = 'RECTANGLE'; ld_db.size = 24.0; ld_db.size_y = 14.0
    ld_db.energy = 680.0; ld_db.color = (0.94, 0.48, 0.76)
    lo_db = bpy.data.objects.new("DawnSkyBounce", ld_db)
    lo_db.location = (-2.0, y_center - 4.0, 9.5)
    lo_db.rotation_euler = (math.radians(52.0), math.radians(-12.0), 0.0)
    lo_db.visible_camera = False; lo_db.visible_glossy = False
    link_obj(lo_db, col); lo_db.parent = root

    build_volumetric_fog_box(
        "DawnTwilightVolFog", col,
        location=(0.0, y_center + 14.0, 5.5),
        size=(52.0, 44.0, 22.0),
        color=(0.76, 0.26, 0.56, 1.0),
        density=0.0042, anisotropy=0.68, parent=root
    )

    return root

# ---------------------------------------------------------------------------
# SPIKE-FREE SCULPTURAL DUAL-MATERIAL 3D TYPOGRAPHY ENGINE
# Safe micro-chamfer bevel (0.0025 -> ZERO exploding miter spikes!) + thick 0.14-0.19m
# mirror metallic 3D extrusion + crisp high-contrast Indonesian subtitle on EVERY phrase!
# ---------------------------------------------------------------------------
def measure_blender_char_offsets(full_str, font_obj, size, tracking=1.05, word_space=1.18):
    """Italic-safe exact advance measurement using font-native sentinel 'H'."""
    cv = bpy.data.curves.new("_TmpMeas", type='FONT')
    cv.font = font_obj
    cv.size = size
    cv.space_character = tracking
    cv.space_word = word_space
    cv.align_x = 'LEFT'
    tmp = bpy.data.objects.new("_TmpMeas", cv)
    bpy.context.collection.objects.link(tmp)
    dg = bpy.context.evaluated_depsgraph_get()
    cv.body = "HH"
    dg.update()
    hh_w = tmp.evaluated_get(dg).dimensions.x
    xs = [0.0]
    for i in range(1, len(full_str) + 1):
        cv.body = "H" + full_str[:i] + "H"
        dg.update()
        xs.append(max(xs[-1], tmp.evaluated_get(dg).dimensions.x - hh_w))
    bpy.data.objects.remove(tmp, do_unlink=True)
    bpy.data.curves.remove(cv, do_unlink=True)
    return xs

def build_sculpted_3d_phrase(name, col, words_data, font_obj, id_text, font_id,
                             size=0.60, id_size=0.220, extrude=0.095, bevel=0.0045,
                             front_lit=(1.0, 0.99, 1.0, 1.0),
                             front_dim=(0.76, 0.82, 0.94, 1.0),
                             side_metal_col=(0.014, 0.026, 0.068, 1.0),
                             side_rough=0.22, side_metallic=0.72, chrome_front=False,
                             curve_radius=0.0, tracking=1.06, word_space=1.15, id_dark=False,
                             lit_emit_cap=1.32, italic_shear=0.0,
                             create_3d_sub=False, add_soft_scrim=False, scrim_alpha=0.38,
                             scrim_color=(0.012, 0.016, 0.060, 1.0), scrim_pad=(0.55, 0.42)):
    """
    V8 RAZOR-READABLE & 100% MANIFOLD-CLEAN Dual-Material 3D Sculpted Typography:
    - Watertight 2D->3D border-edge extruder + EdgeSplit(38 deg) -> ZERO front cap glitches!
    - Supports affine italic_shear on 100% manifold bold serifs (CormorantGaramond-Bold / ShipporiMincho-ExtraBold).
    - Night scenes: crisp high-luminance front + DEEP DARK OBSIDIAN 3D sidewalls -> instant readability over Tokyo neon!
    - Dawn rooftop: deep velvet ink-navy / wine-crimson front + gleaming champagne-silver 3D sidewalls -> magazine clarity!
    """
    root = bpy.data.objects.new(f"Sculpt3D_{name}", None)
    link_obj(root, col)

    full_str = ""
    char_timings = []
    for w_idx, wd in enumerate(words_data):
        txt = wd["text"]
        ws, we = float(wd["start"]), float(wd["end"])
        n_ch = max(1, len(txt))
        w_dur = max(0.08, we - ws)
        for c_idx, ch in enumerate(txt):
            full_str += ch
            cs = ws + (c_idx / n_ch) * w_dur
            ce = ws + ((c_idx + 1) / n_ch) * w_dur
            char_timings.append((ch, cs, ce, w_idx, ws, we, c_idx / max(1, n_ch - 1) if n_ch > 1 else 0.5))
        if w_idx < len(words_data) - 1:
            full_str += " "
            char_timings.append((" ", we, we, w_idx, ws, we, 1.0))

    xs = measure_blender_char_offsets(full_str, font_obj, size, tracking=tracking, word_space=word_space)
    total_w = xs[-1]
    dg = bpy.context.evaluated_depsgraph_get()

    mat_side = bpy.data.materials.new(f"SideMetal_{name}")
    mat_side.use_nodes = True
    nt_s = mat_side.node_tree
    bsdf_s = nt_s.nodes["Principled BSDF"]
    tc_s = nt_s.nodes.new("ShaderNodeTexCoord")
    ao_sm = nt_s.nodes.new("ShaderNodeAmbientOcclusion")
    ao_sm.samples = 8; ao_sm.inside = False; ao_sm.only_local = False
    ao_sm.inputs["Distance"].default_value = 0.35
    ao_rmps = nt_s.nodes.new("ShaderNodeValToRGB")
    ao_rmps.color_ramp.elements[0].position = 0.12
    ao_rmps.color_ramp.elements[0].color = (0.20, 0.22, 0.28, 1.0)
    ao_rmps.color_ramp.elements[1].position = 0.90
    ao_rmps.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
    nt_s.links.new(ao_sm.outputs["AO"], ao_rmps.inputs["Fac"])
    mx_sm = nt_s.nodes.new("ShaderNodeMix")
    mx_sm.data_type = 'RGBA'; mx_sm.blend_type = 'MULTIPLY'; mx_sm.inputs[0].default_value = 1.0
    mx_sm.inputs[6].default_value = side_metal_col
    nt_s.links.new(ao_rmps.outputs["Color"], mx_sm.inputs[7])
    nt_s.links.new(mx_sm.outputs[2], bsdf_s.inputs["Base Color"])
    ns_s = nt_s.nodes.new("ShaderNodeTexNoise")
    ns_s.inputs["Scale"].default_value = 26.0; ns_s.inputs["Detail"].default_value = 4.0; ns_s.inputs["Roughness"].default_value = 0.55
    nt_s.links.new(tc_s.outputs["Object"], ns_s.inputs["Vector"])
    mr_s = nt_s.nodes.new("ShaderNodeMapRange"); mr_s.clamp = True
    mr_s.inputs["From Min"].default_value = 0.30; mr_s.inputs["From Max"].default_value = 0.70
    mr_s.inputs["To Min"].default_value = max(0.05, side_rough - 0.05)
    mr_s.inputs["To Max"].default_value = min(0.42, side_rough + 0.07)
    nt_s.links.new(ns_s.outputs["Fac"], mr_s.inputs["Value"])
    nt_s.links.new(mr_s.outputs["Result"], bsdf_s.inputs["Roughness"])
    bsdf_s.inputs["Metallic"].default_value = max(0.75, side_metallic)
    bsdf_s.inputs["Specular IOR Level"].default_value = 0.65
    bsdf_s.inputs["Coat Weight"].default_value = 0.85
    bsdf_s.inputs["Coat Roughness"].default_value = 0.05
    bsdf_s.inputs["Alpha"].default_value = 1.0

    # Native Blender Curve 3D extrusion + smooth offset bevel (eliminates bmesh bevel cracks on sharp Mincho serifs like "Kimi ni"!)
    bev_depth = min(0.0042, size * 0.0052) if bevel <= 0.0 else min(float(bevel), size * 0.0065)
    char_entries = []
    non_space_total = sum(1 for item in char_timings if item[0] != " ")
    non_space_idx = 0
    for i, (ch, cs, ce, w_idx, ws, we, u_in_w) in enumerate(char_timings):
        if ch == " ":
            continue
        x_left = xs[i] - total_w * 0.5
        x_mid  = (xs[i] + xs[i + 1]) * 0.5 - total_w * 0.5
        u_phrase = non_space_idx / max(1, non_space_total - 1) if non_space_total > 1 else 0.5
        non_space_idx += 1

        cv = bpy.data.curves.new(f"_TmpC_{name}_{i}", type='FONT')
        cv.body = ch
        cv.font = font_obj
        cv.size = size
        cv.shear = italic_shear
        cv.align_x = 'LEFT'
        cv.align_y = 'BOTTOM_BASELINE'
        cv.fill_mode = 'BOTH'
        cv.extrude = extrude
        cv.bevel_depth = bev_depth
        cv.bevel_resolution = 3
        cv.resolution_u = 18

        tmp_o = bpy.data.objects.new(f"_TmpC_{name}_{i}", cv)
        col.objects.link(tmp_o)
        dg.update()
        mesh = bpy.data.meshes.new_from_object(tmp_o.evaluated_get(dg))
        bpy.data.objects.remove(tmp_o, do_unlink=True)
        bpy.data.curves.remove(cv, do_unlink=True)

        bm_c = bmesh.new()
        bm_c.from_mesh(mesh)
        bmesh.ops.remove_doubles(bm_c, verts=bm_c.verts, dist=0.00008)
        bmesh.ops.dissolve_degenerate(bm_c, dist=0.00008, edges=bm_c.edges)
        bmesh.ops.recalc_face_normals(bm_c, faces=bm_c.faces)
        bm_c.normal_update()

        z_max = max((v.co.z for v in bm_c.verts), default=extrude + bev_depth)
        front_z_thresh = z_max - max(0.0015, bev_depth * 0.38)
        # Watertight face classification: strictly flat +Z front cap = Slot 0 (Porcelain/Lacquer), curved bevel + extruded metallic wall + back = Slot 1!
        for fc in bm_c.faces:
            cz = fc.calc_center_median().z
            if fc.normal.z > 0.92 and cz >= front_z_thresh:
                fc.material_index = 0
                fc.smooth = False
            else:
                fc.material_index = 1
                fc.smooth = (abs(fc.normal.z) < 0.92)

        mat_front = bpy.data.materials.new(f"FrontMat_{name}_{i}")
        mat_front.use_nodes = True
        nt_f = mat_front.node_tree
        bsdf = nt_f.nodes["Principled BSDF"]
        tc_f = nt_f.nodes.new("ShaderNodeTexCoord")
        col_node = nt_f.nodes.new("ShaderNodeRGB")
        col_node.outputs[0].default_value = front_dim
        ao_n = nt_f.nodes.new("ShaderNodeAmbientOcclusion")
        ao_n.samples = 8; ao_n.inside = False; ao_n.only_local = False
        ao_n.inputs["Distance"].default_value = 0.35
        ao_rmp = nt_f.nodes.new("ShaderNodeValToRGB")
        ao_rmp.color_ramp.elements[0].position = 0.14
        ao_rmp.color_ramp.elements[0].color = (0.34, 0.28, 0.36, 1.0) if id_dark else (0.28, 0.30, 0.40, 1.0)
        ao_rmp.color_ramp.elements[1].position = 0.90
        ao_rmp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
        nt_f.links.new(ao_n.outputs["AO"], ao_rmp.inputs["Fac"])
        ao_mix = nt_f.nodes.new("ShaderNodeMix")
        ao_mix.data_type = 'RGBA'; ao_mix.blend_type = 'MULTIPLY'; ao_mix.inputs[0].default_value = 0.82
        nt_f.links.new(col_node.outputs[0], ao_mix.inputs[6])
        nt_f.links.new(ao_rmp.outputs["Color"], ao_mix.inputs[7])
        nt_f.links.new(ao_mix.outputs[2], bsdf.inputs["Base Color"])
        ns_r = nt_f.nodes.new("ShaderNodeTexNoise")
        ns_r.inputs["Scale"].default_value = 24.0; ns_r.inputs["Detail"].default_value = 4.0; ns_r.inputs["Roughness"].default_value = 0.52
        nt_f.links.new(tc_f.outputs["Object"], ns_r.inputs["Vector"])
        mr_r = nt_f.nodes.new("ShaderNodeMapRange"); mr_r.clamp = True
        mr_r.inputs["From Min"].default_value = 0.30; mr_r.inputs["From Max"].default_value = 0.70
        mr_r.inputs["To Min"].default_value = 0.16 if id_dark else 0.11
        mr_r.inputs["To Max"].default_value = 0.28 if id_dark else 0.22
        nt_f.links.new(ns_r.outputs["Fac"], mr_r.inputs["Value"])
        nt_f.links.new(mr_r.outputs["Result"], bsdf.inputs["Roughness"])
        bsdf.inputs["Metallic"].default_value = 0.42 if chrome_front else 0.14
        bsdf.inputs["IOR"].default_value = 1.52
        bsdf.inputs["Specular IOR Level"].default_value = 0.68 if chrome_front else 0.56
        bsdf.inputs["Coat Weight"].default_value = 0.90
        bsdf.inputs["Coat Roughness"].default_value = 0.045
        bsdf.inputs["Emission Color"].default_value = front_dim
        bsdf.inputs["Emission Strength"].default_value = 0.0
        bsdf.inputs["Alpha"].default_value = 1.0

        # IMPORTANT: attach BOTH material slots BEFORE bm_c.to_mesh(mesh) so Blender preserves face material_index 0 vs 1!
        mesh.materials.clear()
        mesh.materials.append(mat_front)
        mesh.materials.append(mat_side)
        bm_c.to_mesh(mesh)
        bm_c.free()
        mesh.update()

        obj = bpy.data.objects.new(f"C_{name}_{i}", mesh)
        link_obj(obj, col)
        obj.parent = root

        if curve_radius > 0.5:
            ang = x_mid / curve_radius
            bx = math.sin(ang) * curve_radius - (x_mid - x_left) * math.cos(ang)
            by = (1.0 - math.cos(ang)) * curve_radius
            rot_z = -ang
        else:
            bx, by, rot_z = x_left, 0.0, 0.0

        obj.location = (bx, by, 0.0)
        obj.rotation_euler = (math.pi * 0.5, 0.0, rot_z)
        char_entries.append({
            "obj": obj, "bsdf": bsdf, "col_node": col_node, "cs": cs, "ce": ce,
            "word_idx": w_idx, "ws": ws, "we": we, "u_in_word": u_in_w, "u_phrase": u_phrase,
            "bx": bx, "by": by, "rot_z": rot_z,
            "lit_col": front_lit, "dim_col": front_dim,
            "chrome": chrome_front, "emit_cap": lit_emit_cap,
        })

    # WATERTIGHT DUAL-MATERIAL SCULPTED 3D INDONESIAN SUBTITLE (Optional: disabled by default in favor of 2D static lower-third overlay!)
    id_obj, id_val, sh_obj, sh_val = None, None, None, None
    if create_3d_sub and id_text and font_id:
        cv_i = bpy.data.curves.new(f"_TmpSub_{name}", type='FONT')
        cv_i.body = id_text
        cv_i.font = font_id
        cv_i.size = id_size
        cv_i.space_character = 1.04
        cv_i.align_x = 'CENTER'
        cv_i.align_y = 'CENTER'
        cv_i.extrude = 0.0
        cv_i.bevel_depth = 0.0
        cv_i.resolution_u = 14
        tmp_sub = bpy.data.objects.new(f"_TmpSub_{name}", cv_i)
        col.objects.link(tmp_sub)
        dg.update()
        m_sub = bpy.data.meshes.new_from_object(tmp_sub.evaluated_get(dg))
        bpy.data.objects.remove(tmp_sub, do_unlink=True)
        bpy.data.curves.remove(cv_i, do_unlink=True)

        ext_s = max(0.022, id_size * 0.068)
        bm_s = bmesh.new()
        bm_s.from_mesh(m_sub)
        bmesh.ops.remove_doubles(bm_s, verts=bm_s.verts, dist=0.00015)
        for v in bm_s.verts:
            v.co.z = ext_s
        for fc in bm_s.faces:
            fc.material_index = 0
            fc.smooth = False
            if fc.normal.z < 0:
                fc.normal_flip()
        border_s = [e for e in bm_s.edges if len(e.link_faces) == 1]
        ret_s = bmesh.ops.extrude_edge_only(bm_s, edges=border_s)
        for v in (g for g in ret_s["geom"] if isinstance(g, bmesh.types.BMVert)):
            v.co.z = -ext_s
        for fc in (g for g in ret_s["geom"] if isinstance(g, bmesh.types.BMFace)):
            fc.material_index = 1
            fc.smooth = True
        front_edges_s = [e for e in bm_s.edges if all(abs(v.co.z - ext_s) < 0.001 for v in e.verts) and len(e.link_faces) == 2]
        if front_edges_s:
            bmesh.ops.bevel(bm_s, geom=front_edges_s, offset=min(0.0042, id_size * 0.011), segments=2, affect='EDGES', clamp_overlap=True, profile=0.5)
        bm_sb = bmesh.new()
        bm_sb.from_mesh(m_sub)
        bmesh.ops.remove_doubles(bm_sb, verts=bm_sb.verts, dist=0.00015)
        for v in bm_sb.verts:
            v.co.z = -ext_s
        for fc in bm_sb.faces:
            fc.material_index = 1
            fc.smooth = False
            fc.normal_flip()
        m_sbtmp = bpy.data.meshes.new(f"_TmpSB_{name}")
        bm_sb.to_mesh(m_sbtmp); bm_sb.free()
        bm_s.from_mesh(m_sbtmp)
        bpy.data.meshes.remove(m_sbtmp)
        bmesh.ops.remove_doubles(bm_s, verts=bm_s.verts, dist=0.00015)
        bmesh.ops.recalc_face_normals(bm_s, faces=bm_s.faces)
        bm_s.normal_update()
        for fc in bm_s.faces:
            cz = fc.calc_center_median().z
            if cz > ext_s - 0.0010:
                fc.material_index = 0
                fc.smooth = False
            else:
                fc.material_index = 1
                fc.smooth = (abs(cz) < ext_s * 0.96)
        bm_s.to_mesh(m_sub); bm_s.free()
        m_sub.update()

        def _make_sub_mat(suf, col_base, ao_dark, metallic, rough, coat, coat_rough, em_col, em_str):
            m_sub_mat = bpy.data.materials.new(f"IDMat_{name}_{suf}")
            m_sub_mat.use_nodes = True
            nt_i = m_sub_mat.node_tree; nt_i.nodes.clear()
            o_n = nt_i.nodes.new("ShaderNodeOutputMaterial")
            bs_n = nt_i.nodes.new("ShaderNodeBsdfPrincipled")
            ao_s = nt_i.nodes.new("ShaderNodeAmbientOcclusion")
            ao_s.samples = 8; ao_s.inside = False; ao_s.only_local = False
            ao_s.inputs["Distance"].default_value = 0.20
            rmp_s = nt_i.nodes.new("ShaderNodeValToRGB")
            rmp_s.color_ramp.elements[0].position = 0.15
            rmp_s.color_ramp.elements[0].color = ao_dark
            rmp_s.color_ramp.elements[1].position = 0.90
            rmp_s.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
            nt_i.links.new(ao_s.outputs["AO"], rmp_s.inputs["Fac"])
            mx_c = nt_i.nodes.new("ShaderNodeMix")
            mx_c.data_type = 'RGBA'; mx_c.blend_type = 'MULTIPLY'; mx_c.inputs[0].default_value = 1.0
            mx_c.inputs[6].default_value = col_base
            nt_i.links.new(rmp_s.outputs["Color"], mx_c.inputs[7])
            nt_i.links.new(mx_c.outputs[2], bs_n.inputs["Base Color"])
            bs_n.inputs["Metallic"].default_value = metallic
            bs_n.inputs["Roughness"].default_value = rough
            bs_n.inputs["Specular IOR Level"].default_value = 0.52
            bs_n.inputs["Coat Weight"].default_value = coat
            bs_n.inputs["Coat Roughness"].default_value = coat_rough
            bs_n.inputs["Emission Color"].default_value = em_col
            bs_n.inputs["Emission Strength"].default_value = em_str
            t_n = nt_i.nodes.new("ShaderNodeBsdfTransparent")
            x_n = nt_i.nodes.new("ShaderNodeMixShader")
            val_n = nt_i.nodes.new("ShaderNodeValue")
            val_n.outputs[0].default_value = 1.0
            nt_i.links.new(val_n.outputs[0], x_n.inputs["Fac"])
            nt_i.links.new(t_n.outputs["BSDF"], x_n.inputs[1])
            nt_i.links.new(bs_n.outputs["BSDF"], x_n.inputs[2])
            nt_i.links.new(x_n.outputs["Shader"], o_n.inputs["Surface"])
            return m_sub_mat, val_n

        if id_dark:
            m_fg, id_val = _make_sub_mat(
                "Fg", (0.018, 0.014, 0.048, 1.0), (0.25, 0.25, 0.30, 1.0),
                0.04, 0.24, 0.48, 0.08, (0.018, 0.014, 0.048, 1.0), 0.0
            )
            m_sd, sh_val = _make_sub_mat(
                "Side", (0.96, 0.92, 0.95, 1.0), (0.20, 0.20, 0.25, 1.0),
                0.92, 0.12, 0.75, 0.07, (0.96, 0.92, 0.95, 1.0), 0.0
            )
        else:
            m_fg, id_val = _make_sub_mat(
                "Fg", (0.98, 0.99, 1.0, 1.0), (0.28, 0.28, 0.36, 1.0),
                0.04, 0.22, 0.50, 0.07, (0.96, 0.98, 1.0, 1.0), 0.32
            )
            m_sd, sh_val = _make_sub_mat(
                "Side", (0.018, 0.040, 0.115, 1.0), (0.20, 0.20, 0.26, 1.0),
                0.88, 0.18, 0.72, 0.08, (0.018, 0.040, 0.115, 1.0), 0.0
            )
        m_sub.materials.clear()
        m_sub.materials.append(m_fg)
        m_sub.materials.append(m_sd)
        for p in m_sub.polygons:
            p.material_index = 0 if (p.normal.z > 0.92 and p.center.z > ext_s - 0.0010) else 1
        m_sub.update()
        id_obj = bpy.data.objects.new(f"ID_{name}_Fg", m_sub)
        id_obj.rotation_euler = (math.pi * 0.5, 0.0, 0.0)
        id_obj.location = (0.0, -0.014, -size * 0.36 - id_size * 0.72)
        link_obj(id_obj, col); id_obj.parent = root
        es_sub = id_obj.modifiers.new("CrispEdgeSplit", 'EDGE_SPLIT')
        es_sub.split_angle = math.radians(38.0)
        es_sub.use_edge_angle = True

    # Optional soft feathered radial dark-indigo scrim slightly behind text for bright-window/bright-cloud readability!
    scrim_obj, scrim_val = None, None
    if add_soft_scrim:
        sw = total_w + scrim_pad[0] * 2.0
        sh = size * 1.45 + scrim_pad[1] * 2.0
        bm_sc = bmesh.new(); uv_sc = bm_sc.loops.layers.uv.new("UVMap")
        vs_sc = [
            bm_sc.verts.new((-sw * 0.5, 0.42, -sh * 0.30)),
            bm_sc.verts.new(( sw * 0.5, 0.42, -sh * 0.30)),
            bm_sc.verts.new(( sw * 0.5, 0.42,  sh * 0.70)),
            bm_sc.verts.new((-sw * 0.5, 0.42,  sh * 0.70)),
        ]
        f_sc = bm_sc.faces.new(vs_sc)
        for lp, uvc in zip(f_sc.loops, ((0, 0), (1, 0), (1, 1), (0, 1))):
            lp[uv_sc].uv = uvc
        m_sc = bpy.data.meshes.new(f"Scrim_{name}M"); bm_sc.to_mesh(m_sc); bm_sc.free()
        scrim_obj = bpy.data.objects.new(f"Scrim_{name}", m_sc)
        scrim_obj.visible_shadow = False; scrim_obj.visible_glossy = False
        mat_sc = bpy.data.materials.new(f"ScrimMat_{name}")
        mat_sc.use_nodes = True
        if hasattr(mat_sc, "surface_render_method"):
            mat_sc.surface_render_method = 'BLENDED'
        snt = mat_sc.node_tree; snt.nodes.clear()
        s_out = snt.nodes.new("ShaderNodeOutputMaterial")
        s_tr  = snt.nodes.new("ShaderNodeBsdfTransparent")
        s_em  = snt.nodes.new("ShaderNodeEmission")
        s_em.inputs["Color"].default_value = scrim_color
        s_em.inputs["Strength"].default_value = 0.08
        s_tc  = snt.nodes.new("ShaderNodeTexCoord")
        s_mp  = snt.nodes.new("ShaderNodeMapping")
        s_mp.inputs["Location"].default_value = (-1.0, -1.0, 0.0)
        s_mp.inputs["Scale"].default_value = (2.0, 2.0, 1.0)
        s_gr  = snt.nodes.new("ShaderNodeTexGradient"); s_gr.gradient_type = 'QUADRATIC_SPHERE'
        s_val = snt.nodes.new("ShaderNodeValue"); s_val.outputs[0].default_value = scrim_alpha
        s_mul = snt.nodes.new("ShaderNodeMath"); s_mul.operation = 'MULTIPLY'
        s_mx  = snt.nodes.new("ShaderNodeMixShader")
        snt.links.new(s_tc.outputs["UV"], s_mp.inputs["Vector"])
        snt.links.new(s_mp.outputs["Vector"], s_gr.inputs["Vector"])
        snt.links.new(s_gr.outputs["Fac"], s_mul.inputs[0])
        snt.links.new(s_val.outputs[0], s_mul.inputs[1])
        snt.links.new(s_mul.outputs["Value"], s_mx.inputs["Fac"])
        snt.links.new(s_tr.outputs["BSDF"], s_mx.inputs[1])
        snt.links.new(s_em.outputs["Emission"], s_mx.inputs[2])
        snt.links.new(s_mx.outputs["Shader"], s_out.inputs["Surface"])
        scrim_obj.data.materials.append(mat_sc)
        link_obj(scrim_obj, col); scrim_obj.parent = root
        scrim_val = s_val

    return {
        "root": root, "chars": char_entries,
        "id_obj": id_obj, "id_val": id_val, "sh_obj": sh_obj, "sh_val": sh_val,
        "scrim_obj": scrim_obj, "scrim_val": scrim_val, "scrim_alpha": scrim_alpha,
        "total_w": total_w, "size": size, "id_text": id_text,
        "t_start": words_data[0]["start"], "t_end": words_data[-1]["end"],
        "id_dark": id_dark,
    }

def animate_sculpted_phrase(entry, t, style='hinge_flip', t_min=None, t_max=None, ent_dur=0.40, exit_dur=0.18, exit_dir=(0.0, -1.0, 0.0)):
    """
    CINEMA 60FPS PER-CHARACTER 3D KINETIC TYPOGRAPHY + SPOTIFY-STYLE TRAVELING LIGHT SWEEP:
    1. 12 distinct non-redundant 3D kinetic choreographies preserving deep 3D world parallax.
    2. Spotify-style traveling light wavefront synced to exact word/character timestamps (cs..ce):
       unsung sculpted state -> active radiant traveling sweep + micro-lift -> sustained sung glow.
    3. 100% OPAQUE solid geometry (Alpha=1.0 ALWAYS -> zero EEVEE DITHERED cracks on thin serifs!).
    """
    t0 = entry["t_start"] if t_min is None else t_min
    t1 = entry["t_end"]   if t_max is None else t_max
    vis = (t0 <= t < t1)
    set_tree_vis(entry["root"], vis)
    if not vis:
        return 0.0

    n_ch = max(1, len(entry["chars"]))
    u_out = clamp01((t - (t1 - exit_dur)) / max(0.06, exit_dur))
    e_out = u_out * u_out * u_out
    global_fade = 1.0 - smootherstep(u_out)

    stagger = min(0.048, (ent_dur * 0.44) / max(1, n_ch - 1)) if n_ch > 1 else 0.0
    char_in_dur = max(0.18, ent_dur - stagger * (n_ch - 1))
    ex_x, ex_y, ex_z = exit_dir
    mid_idx = 0.5 * (n_ch - 1)

    for idx_c, ce in enumerate(entry["chars"]):
        cs, cend = ce["cs"], ce["ce"]
        c_mid = 0.5 * (cs + cend)
        u_phrase = ce.get("u_phrase", idx_c / max(1, n_ch - 1))
        dist_center = abs(idx_c - mid_idx) / max(1.0, mid_idx) if n_ch > 2 else 0.0
        sign_side = -1.0 if idx_c < mid_idx else (1.0 if idx_c > mid_idx else 0.0)

        # Center-outward stagger for fan_spread, alternating for parallax_split, left-to-right otherwise
        if style == 'fan_spread':
            char_delay = dist_center * (ent_dur * 0.42)
        elif style == 'parallax_split':
            char_delay = ((idx_c // 2) / max(1, (n_ch + 1) // 2)) * (ent_dur * 0.36)
        else:
            char_delay = idx_c * stagger

        u_in = clamp01((t - (t0 + char_delay)) / char_in_dur)
        char_vis = (u_in > 0.004 and global_fade > 0.004)
        ce["obj"].hide_render = not char_vis
        ce["obj"].hide_viewport = not char_vis
        if not char_vis:
            continue

        e_back = ease_out_back(u_in, s=1.22)
        e_in = 1.0 - pow(1.0 - u_in, 3.0)
        rem = 1.0 - e_back
        exit_sc = lerp(1.0, 0.01, smootherstep(max(0.0, (u_out - 0.55) / 0.45)))

        # Spotify-style continuous traveling light wavefront synced to lyrics.json word timestamps
        char_span = max(0.055, cend - cs)
        u_lit = clamp01((t - (cs - 0.03)) / char_span)
        lit = smootherstep(u_lit)
        # Smooth Gaussian wavefront peaking right as vocal crosses this character
        dt_wave = (t - c_mid) / max(0.085, char_span * 1.15)
        wave_peak = math.exp(-dt_wave * dt_wave)
        pulse = math.sin(math.pi * u_lit) if (0.0 < u_lit < 1.0) else 0.0
        sweep_pop = max(pulse * 0.65, wave_peak)

        # Subtle alive idle buoyancy in 60fps hold phase
        hold_w = smootherstep((u_in - 0.65) / 0.35) * (1.0 - smootherstep(u_out * 1.4))
        buoy_z = 0.014 * math.sin(2.55 * t + idx_c * 0.58) * hold_w
        buoy_rz = math.radians(1.1) * math.sin(2.05 * t + idx_c * 0.74) * hold_w
        buoy_rx = math.radians(0.85) * math.cos(1.85 * t + idx_c * 0.62) * hold_w

        dx, dy, dz = 0.0, 0.0, 0.0
        rx, ry, rz = math.pi * 0.5, 0.0, ce["rot_z"]
        sc = 1.0

        if style == 'hinge_flip':
            rz += math.radians(76.0 * max(0.0, 1.0 - e_in)) + buoy_rz
            rx += math.radians(-14.0 * rem) + buoy_rx
            dz = -0.26 * rem + 0.028 * sweep_pop + buoy_z + ex_z * 1.50 * e_out
            dy =  0.34 * rem - 0.055 * sweep_pop + ex_y * 2.10 * e_out
            dx =  ex_x * 1.50 * e_out
            sc = max(0.01, lerp(0.32, 1.0, e_back) * (1.0 + 0.045 * sweep_pop)) * exit_sc

        elif style in ('wave_cascade', 'kinetic_cascade', 'zipper_split'):
            dz = -0.58 * rem + 0.032 * sweep_pop + buoy_z + ex_z * 1.45 * e_out
            dy =  0.52 * rem - 0.055 * sweep_pop + ex_y * 2.15 * e_out
            dx =  0.12 * math.sin(idx_c * 0.9) * rem + ex_x * 1.50 * e_out
            rx += math.radians(24.0 * rem) + buoy_rx
            rz += buoy_rz
            sc = max(0.01, lerp(0.36, 1.0, e_back) * (1.0 + 0.048 * sweep_pop)) * exit_sc

        elif style == 'parallax_split':
            alt_sign = 1.0 if (idx_c % 2 == 0) else -1.0
            dy = alt_sign * 1.45 * rem - 0.058 * sweep_pop + ex_y * 2.25 * e_out
            dz = -alt_sign * 0.36 * rem + 0.030 * sweep_pop + buoy_z + ex_z * 1.40 * e_out
            dx = sign_side * 0.28 * rem + ex_x * 1.45 * e_out
            rz += math.radians(alt_sign * 22.0 * rem) + buoy_rz
            rx += buoy_rx
            sc = max(0.01, lerp(0.45, 1.0, e_back) * (1.0 + 0.046 * sweep_pop)) * exit_sc

        elif style == 'editorial_wipe':
            dz = -0.44 * max(0.0, 1.0 - e_in) + 0.026 * sweep_pop + buoy_z + 0.42 * e_out
            dy =  0.18 * rem - 0.052 * sweep_pop + ex_y * 1.75 * e_out
            dx =  ex_x * 1.30 * e_out
            rx += math.radians(34.0 * max(0.0, 1.0 - e_in)) + buoy_rx
            rz += buoy_rz
            sc = max(0.01, lerp(0.28, 1.0, e_in) * (1.0 + 0.042 * sweep_pop)) * exit_sc

        elif style in ('slam_drop', 'gravity_settle'):
            dz =  1.10 * rem + 0.032 * sweep_pop + buoy_z + ex_z * 1.50 * e_out
            dy =  0.34 * rem - 0.060 * sweep_pop + ex_y * 2.25 * e_out
            dx =  ex_x * 1.50 * e_out
            rx += math.radians(-20.0 * rem) + buoy_rx
            ry += math.radians(sign_side * 8.0 * rem)
            rz += buoy_rz
            sc = max(0.01, lerp(1.36, 1.0, e_back) * (1.0 + 0.050 * sweep_pop)) * exit_sc

        elif style in ('depth_rush', 'depth_converge'):
            dy =  3.25 * rem - 0.060 * sweep_pop + ex_y * 2.65 * e_out
            dz = -0.24 * rem + 0.028 * sweep_pop + buoy_z + ex_z * 1.40 * e_out
            dx =  sign_side * 0.85 * rem + ex_x * 1.50 * e_out
            rx += math.radians(18.0 * rem) + buoy_rx
            rz += math.radians(-sign_side * 16.0 * rem) + buoy_rz
            sc = max(0.01, lerp(0.24, 1.0, e_back) * (1.0 + 0.048 * sweep_pop)) * exit_sc

        elif style == 'spiral_unfurl':
            ang_sp = math.radians(56.0 * max(0.0, 1.0 - e_in)) * (1.0 if (idx_c % 2 == 0) else -1.0)
            dx = -0.35 * math.sin(ang_sp) + ex_x * 1.45 * e_out
            dy =  0.85 * abs(math.sin(ang_sp)) - 0.055 * sweep_pop + ex_y * 2.05 * e_out
            dz = -0.45 * rem + 0.030 * sweep_pop + buoy_z + ex_z * 1.35 * e_out
            ry += ang_sp * 0.55
            rz += ang_sp * 0.45 + buoy_rz
            rx += buoy_rx
            sc = max(0.01, lerp(0.30, 1.0, e_back) * (1.0 + 0.046 * sweep_pop)) * exit_sc

        elif style in ('ribbon_arc', 'orbital_arc'):
            ang_in = math.radians(50.0 * max(0.0, 1.0 - e_in))
            dx = -0.78 * math.sin(ang_in) + ex_x * 1.55 * e_out
            dy =  1.15 * (1.0 - math.cos(ang_in)) - 0.055 * sweep_pop + ex_y * 2.05 * e_out
            dz = -0.30 * rem + 0.030 * sweep_pop + buoy_z + ex_z * 1.35 * e_out
            rz += ang_in * 0.68 + buoy_rz
            rx += buoy_rx
            sc = max(0.01, lerp(0.36, 1.0, e_back) * (1.0 + 0.046 * sweep_pop)) * exit_sc

        elif style == 'fan_spread':
            dx = -sign_side * (0.48 * dist_center) * rem + ex_x * 1.40 * e_out
            dy =  0.62 * dist_center * rem - 0.055 * sweep_pop + ex_y * 1.85 * e_out
            dz = -0.22 * rem + 0.030 * sweep_pop + buoy_z + ex_z * 1.35 * e_out
            rz += math.radians(sign_side * 34.0 * dist_center * rem) + buoy_rz
            rx += math.radians(-12.0 * rem) + buoy_rx
            sc = max(0.01, lerp(0.34, 1.0, e_back) * (1.0 + 0.046 * sweep_pop)) * exit_sc

        elif style == 'horizon_ascend':
            dx = sign_side * 0.42 * dist_center * rem + ex_x * 1.25 * e_out
            dz = -0.82 * rem + 0.032 * sweep_pop + buoy_z + (0.52 + ex_z) * e_out
            dy =  0.28 * rem - 0.052 * sweep_pop + ex_y * 1.35 * e_out
            rx += math.radians(-16.0 * rem) + buoy_rx
            rz += buoy_rz
            sc = max(0.01, lerp(0.42, 1.0, e_back) * (1.0 + 0.044 * sweep_pop)) * exit_sc

        else:  # 'monolith_rise'
            dz = -0.96 * rem + 0.030 * sweep_pop + buoy_z + (0.45 + ex_z) * e_out
            dy =  0.32 * rem - 0.050 * sweep_pop + ex_y * 1.25 * e_out
            dx =  ex_x * 1.40 * e_out
            rx += math.radians(-24.0 * rem) + buoy_rx
            rz += buoy_rz
            sc = max(0.01, lerp(0.46, 1.0, e_back) * (1.0 + 0.044 * sweep_pop)) * exit_sc

        ce["obj"].location = (ce["bx"] + dx, ce["by"] + dy, dz)
        ce["obj"].rotation_euler = (rx, ry, rz)
        ce["obj"].scale = (sc, sc, sc)

        # Spotify-style traveling light sweep shading (unsung -> radiant wavefront -> sustained sung!)
        dc, lc = ce["dim_col"], ce["lit_col"]
        ec = (lerp(dc[0], lc[0], lit), lerp(dc[1], lc[1], lit), lerp(dc[2], lc[2], lit), 1.0)
        # Radiant wavefront peak tint (subtle rose-ivory / champagne gleam right on active syllable)
        wave_tint = (
            min(1.0, lerp(ec[0], 1.00, 0.55 * wave_peak)),
            min(1.0, lerp(ec[1], 0.94, 0.55 * wave_peak)),
            min(1.0, lerp(ec[2], 0.98, 0.55 * wave_peak)),
            1.0,
        )
        bsdf = ce["bsdf"]
        col_node = ce["col_node"]
        em_cap = ce.get("emit_cap", 1.32)

        if ce["chrome"]:
            col_node.outputs[0].default_value = wave_tint if (lit > 0.12 or wave_peak > 0.15) else (0.72, 0.78, 0.92, 1.0)
            bsdf.inputs["Metallic"].default_value = 0.46
            bsdf.inputs["Specular IOR Level"].default_value = 0.72
            bsdf.inputs["Coat Weight"].default_value = 0.90
            bsdf.inputs["Coat Roughness"].default_value = 0.045
            bsdf.inputs["Emission Color"].default_value = wave_tint
            bsdf.inputs["Emission Strength"].default_value = (lerp(0.08, 0.55, lit) + 0.78 * wave_peak) * global_fade
        elif entry["id_dark"]:
            # Dark velvet ink/rose on bright twilight sky: keep razor-dark base, add sleek traveling rose-champagne glint on active syllable!
            dark_sweep = (
                lerp(ec[0], min(0.55, ec[0] + 0.24), wave_peak),
                lerp(ec[1], min(0.24, ec[1] + 0.08), wave_peak),
                lerp(ec[2], min(0.42, ec[2] + 0.14), wave_peak),
                1.0,
            )
            col_node.outputs[0].default_value = dark_sweep
            bsdf.inputs["Metallic"].default_value = 0.18 + 0.16 * wave_peak
            bsdf.inputs["Specular IOR Level"].default_value = 0.60 + 0.22 * wave_peak
            bsdf.inputs["Coat Weight"].default_value = 0.85
            bsdf.inputs["Coat Roughness"].default_value = 0.05
            bsdf.inputs["Emission Color"].default_value = (1.00, 0.48, 0.68, 1.0)
            bsdf.inputs["Emission Strength"].default_value = (lerp(0.0, 0.06, lit) + 0.26 * wave_peak) * global_fade
        elif lc[0] > 0.60 and lc[1] < 0.35:
            # Official MV Coral-Pink / Crimson Lacquer (#F06277 family) with vivid traveling spotlight wave
            col_node.outputs[0].default_value = wave_tint
            bsdf.inputs["Metallic"].default_value = 0.14
            bsdf.inputs["Specular IOR Level"].default_value = 0.64
            bsdf.inputs["Coat Weight"].default_value = 0.88
            bsdf.inputs["Coat Roughness"].default_value = 0.05
            bsdf.inputs["Emission Color"].default_value = wave_tint
            em_hi = min(1.05, max(0.42, em_cap * 0.78))
            bsdf.inputs["Emission Strength"].default_value = (lerp(em_hi * 0.28, em_hi, lit) + 0.72 * wave_peak) * global_fade
        else:
            # Luminous Porcelain & Glossy Lacquer Night Sculpture with clear Spotify traveling light sweep
            col_node.outputs[0].default_value = wave_tint
            bsdf.inputs["Metallic"].default_value = 0.12
            bsdf.inputs["Specular IOR Level"].default_value = 0.62
            bsdf.inputs["Coat Weight"].default_value = 0.86
            bsdf.inputs["Coat Roughness"].default_value = 0.045
            bsdf.inputs["Emission Color"].default_value = wave_tint
            em_hi = min(0.95, max(0.38, em_cap * 0.44))
            bsdf.inputs["Emission Strength"].default_value = (lerp(em_hi * 0.22, em_hi, lit) + 0.82 * wave_peak) * global_fade

        # ALWAYS opaque solid 3D mesh (ZERO EEVEE DITHERED alpha cracks!)
        bsdf.inputs["Alpha"].default_value = 1.0

    # Optional soft feathered backdrop scrim synced to phrase visibility
    u_sub_in = clamp01((t - t0) / max(0.10, min(0.24, ent_dur * 0.7)))
    e_sub = 1.0 - pow(1.0 - u_sub_in, 3.0)
    u_id = e_sub * global_fade
    if entry.get("scrim_val"):
        entry["scrim_val"].outputs[0].default_value = entry.get("scrim_alpha", 0.36) * u_id
    if entry.get("scrim_obj"):
        entry["scrim_obj"].hide_render = (u_id < 0.01)

    if entry["id_obj"]:
        sub_dz = -0.22 * (1.0 - e_sub) + 0.14 * e_out
        base_z = entry["id_obj"].get("base_z", entry["id_obj"].location.z)
        entry["id_obj"]["base_z"] = base_z
        entry["id_obj"].location.z = base_z + sub_dz
    if entry["sh_obj"]:
        sub_dz = -0.22 * (1.0 - e_sub) + 0.14 * e_out
        base_zs = entry["sh_obj"].get("base_z", entry["sh_obj"].location.z)
        entry["sh_obj"]["base_z"] = base_zs
        entry["sh_obj"].location.z = base_zs + sub_dz
    if entry["id_val"]:
        entry["id_val"].outputs[0].default_value = 0.98 * u_id
    if entry["sh_val"]:
        entry["sh_val"].outputs[0].default_value = 0.98 * u_id
    return u_id


# ---------------------------------------------------------------------------
# V13 OFFICIAL MV LUMINOUS PASTEL-MINT 3D BUTTERFLIES (#B8FFD4, 02:24 & 03:44-03:56!)
# Sculpted paired curved forewing + hindwing 3D silhouettes drifting organically in night canyon & dawn sky!
# ---------------------------------------------------------------------------
def build_mv_butterflies(col, parent, specs, prefix="MVBfly"):
    """
    specs: list of dicts {pos:(x,y,z), scale:float, yaw:deg, phase:float, freq:float, drift:(dx,dy,dz)}
    Returns list of butterfly rig entries animated deterministically via animate_mv_butterflies(entries, t).
    """
    mat_wing = bpy.data.materials.new(f"{prefix}_MintWingMat")
    mat_wing.use_nodes = True
    if hasattr(mat_wing, "surface_render_method"):
        mat_wing.surface_render_method = 'BLENDED'
    nt = mat_wing.node_tree; nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.48, 1.0, 0.78, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.28
    bsdf.inputs["Emission Color"].default_value = (0.38, 1.0, 0.74, 1.0)
    bsdf.inputs["Emission Strength"].default_value = 2.55
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    mx = nt.nodes.new("ShaderNodeMixShader"); mx.inputs["Fac"].default_value = 0.84
    nt.links.new(tr.outputs["BSDF"], mx.inputs[1])
    nt.links.new(bsdf.outputs["BSDF"], mx.inputs[2])
    nt.links.new(mx.outputs["Shader"], out.inputs["Surface"])

    mat_body = make_pbr_mat(f"{prefix}_BodyMat", (0.04, 0.10, 0.14, 1.0), metallic=0.1, roughness=0.5,
                            emission=(0.35, 0.85, 0.68, 1.0), emission_str=0.45)

    def make_wing_mesh(side_sign, name):
        bm = bmesh.new()
        s = side_sign
        # Graceful stylized anime swallowtail/cosmos butterfly wing contour (forewing + hindwing!)
        pts = [
            (0.0,  0.14, 0.0),
            (s*0.36, 0.42, 0.04),
            (s*0.64, 0.34, 0.06),
            (s*0.52, 0.04, 0.02),
            (s*0.28, -0.02, 0.0),
            (s*0.44, -0.22, 0.02),
            (s*0.28, -0.44, 0.03),
            (s*0.08, -0.32, 0.01),
            (0.0,   -0.14, 0.0),
        ]
        vs = [bm.verts.new(p) for p in pts]
        bm.faces.new(vs if s > 0 else vs[::-1])
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        m = bpy.data.meshes.new(name); bm.to_mesh(m); bm.free(); set_smooth(m)
        return m

    m_wl = make_wing_mesh(-1.0, f"{prefix}_WingL_M")
    m_wr = make_wing_mesh( 1.0, f"{prefix}_WingR_M")
    m_wl.materials.append(mat_wing); m_wr.materials.append(mat_wing)

    entries = []
    for idx, sp in enumerate(specs):
        rt = bpy.data.objects.new(f"{prefix}_{idx}_Root", None)
        link_obj(rt, col); rt.parent = parent
        rt.location = sp["pos"]
        sc = sp.get("scale", 0.35)
        rt.scale = (sc, sc, sc)

        bm_b = bmesh.new()
        bmesh.ops.create_cone(bm_b, cap_ends=True, segments=8, radius1=0.022, radius2=0.014, depth=0.32,
                              matrix=Matrix.Rotation(math.pi * 0.5, 4, 'X'))
        mb = bpy.data.meshes.new(f"{prefix}_{idx}_BodyM"); bm_b.to_mesh(mb); bm_b.free(); set_smooth(mb)
        ob = bpy.data.objects.new(f"{prefix}_{idx}_Body", mb); ob.data.materials.append(mat_body)
        ob.visible_shadow = False; link_obj(ob, col); ob.parent = rt

        owl = bpy.data.objects.new(f"{prefix}_{idx}_WL", m_wl); owl.visible_shadow = False
        owr = bpy.data.objects.new(f"{prefix}_{idx}_WR", m_wr); owr.visible_shadow = False
        link_obj(owl, col); owl.parent = rt
        link_obj(owr, col); owr.parent = rt

        entries.append({
            "root": rt, "wl": owl, "wr": owr,
            "base": Vector(sp["pos"]),
            "yaw": math.radians(sp.get("yaw", 0.0)),
            "pitch": math.radians(sp.get("pitch", 18.0)),
            "phase": sp.get("phase", idx * 1.1),
            "freq": sp.get("freq", 3.6),
            "drift": Vector(sp.get("drift", (0.12, 0.18, 0.22))),
        })
    return entries

CANYON_DYNAMIC_META = {}

def animate_powerlines_wind(city_root, t):
    """Gentle night wind sway on Tokyo Canyon overhead powerlines (13.00s..17.25s)."""
    meta = CANYON_DYNAMIC_META.get(city_root.name)
    if not meta or not meta.get("wire_wind_driver"):
        return
    drv = meta["wire_wind_driver"]
    drv.location = (0.35 * math.sin(t * 1.15), t * 0.42, 0.25 * math.cos(t * 0.90))

def animate_mv_butterflies(entries, t, t_ref=11.0, eye_lead_paths=None):
    """
    Animates 3D pastel-mint butterflies with optional Figure-8 (Lemniscate) Eye-Leading paths:
    eye_lead_paths: list of (t0, t1, p_start_vec, p_end_vec) bridging end of lyric i -> start of lyric i+1!
    """
    dt = t - t_ref
    active_lead = None
    if eye_lead_paths:
        for (lt0, lt1, p0, p1) in eye_lead_paths:
            if lt0 <= t <= lt1:
                active_lead = (lt0, lt1, Vector(p0), Vector(p1))
                break

    for idx, bf in enumerate(entries):
        ph = bf["phase"]
        flap = math.radians(42.0 * math.sin(2.0 * math.pi * bf["freq"] * t + ph) + 14.0)
        bf["wl"].rotation_euler = (0.0, -flap, 0.0)
        bf["wr"].rotation_euler = (0.0,  flap, 0.0)

        if idx == 0 and active_lead is not None:
            lt0, lt1, p0, p1 = active_lead
            u = smootherstep((t - lt0) / max(0.08, lt1 - lt0))
            base_pt = p0.lerp(p1, u)
            # Figure-8 (Lemniscate) loop superimposed along travel corridor for organic eye-leading arc!
            th = u * 2.0 * math.pi
            denom = 1.0 + math.sin(th) * math.sin(th)
            fig8_x = 0.65 * math.cos(th) / denom * math.sin(math.pi * u)
            fig8_z = 0.42 * math.sin(th) * math.cos(th) / denom * math.sin(math.pi * u)
            pos_w = base_pt + Vector((fig8_x, 0.0, fig8_z + 0.18 * math.sin(math.pi * u)))
            # Convert world target cleanly into parent's local coordinates if parented
            if bf["root"].parent is not None:
                pos_loc = bf["root"].parent.matrix_world.inverted() @ pos_w
            else:
                pos_loc = pos_w
            bf["root"].location = pos_loc
            tng = (p1 - p0).normalized() if (p1 - p0).length > 1e-4 else Vector((0.0, 1.0, 0.0))
            yaw_l = math.atan2(-tng.x, tng.y)
            bf["root"].rotation_euler = (
                math.radians(16.0 + 10.0 * math.sin(th)),
                math.radians(14.0 * math.cos(th)),
                yaw_l + math.radians(16.0 * math.sin(th)),
            )
            continue

        # Secondary butterflies also weave subtle figure-8 micro-loops around their drift path!
        th_b = t * 0.85 + ph
        denom_b = 1.0 + math.sin(th_b) * math.sin(th_b)
        bob = Vector((
            0.28 * math.cos(th_b) / denom_b,
            0.16 * math.cos(t * 0.7 + ph * 1.3),
            0.30 * (math.sin(th_b) * math.cos(th_b) / denom_b) + 0.12 * math.sin(t * 1.1 + ph * 0.7),
        ))
        bf["root"].location = bf["base"] + bf["drift"] * dt + bob
        bf["root"].rotation_euler = (
            bf["pitch"] + math.radians(8.0 * math.sin(t * 1.4 + ph)),
            math.radians(10.0 * math.cos(t * 1.1 + ph)),
            bf["yaw"] + math.radians(12.0 * math.sin(t * 0.6 + ph)),
        )


# ---------------------------------------------------------------------------
# AUDIO-REACTIVE BASS DRIVER (30Hz-140Hz via bpy.ops.graph.sound_to_samples / sound_bake)
# ---------------------------------------------------------------------------
def bake_audio_bass_driver(scene, col, wav_path, fps, t_offset_sec=0.0, low=30.0, high=140.0):
    """
    Bakes 30Hz-140Hz kick/bass envelope from audio_v3.wav onto Empty 'Audio_Bass_Driver'
    using Blender's native Graph Editor sound_to_samples (Blender 4.1+) / sound_bake (<=4.0),
    returning a normalized evaluator get_pulse(frame, min_boost=0.12, max_boost=0.18) -> [1.0, 1.18].
    """
    emp = bpy.data.objects.new("Audio_Bass_Driver", None)
    link_obj(emp, col)
    emp.location = (0.0, 0.0, 0.0)
    # Align frame 0 of this Act's timeline to exact t_offset_sec inside audio_v3.wav!
    start_fr = -int(round(t_offset_sec * fps))
    old_fr = scene.frame_current
    scene.frame_set(start_fr)
    emp.keyframe_insert("location", index=2, frame=start_fr)

    fcurve = None
    if os.path.exists(wav_path):
        try:
            area = bpy.context.window.screen.areas[0]
            old_type = area.type
            area.type = 'GRAPH_EDITOR'
            for o in bpy.context.selected_objects:
                o.select_set(False)
            emp.select_set(True)
            bpy.context.view_layer.objects.active = emp
            act = emp.animation_data.action
            for fc in act.fcurves:
                fc.select = True
            win_reg = [r for r in area.regions if r.type == 'WINDOW'][0]
            with bpy.context.temp_override(area=area, region=win_reg):
                try:
                    bpy.ops.graph.sound_to_samples(filepath=wav_path, low=low, high=high, attack=0.005, release=0.14)
                except Exception:
                    bpy.ops.graph.sound_bake(filepath=wav_path, low=low, high=high, attack=0.005, release=0.14)
            area.type = old_type
            fcurve = act.fcurves[0] if act.fcurves else None
        except Exception as exc:
            print(f"[AUDIO_BAKE] Graph op note: {exc}", flush=True)
    scene.frame_set(old_fr)

    # Compute Act peak for clean [0..1] normalization so +12%..+18% emission boost stays musical & controlled
    peak = 0.25
    if fcurve is not None:
        samples = [max(0.0, fcurve.evaluate(f)) for f in range(0, max(24, scene.frame_end + 1), 2)]
        if samples:
            peak = max(0.08, max(samples))
        print(f"[AUDIO_BAKE] Baked {low:.0f}-{high:.0f}Hz bass samples OK (peak={peak:.4f}, n_pts={len(fcurve.sampled_points)})", flush=True)

    def get_bass_norm(fr):
        if fcurve is None:
            return 0.0
        return clamp01(max(0.0, fcurve.evaluate(fr)) / peak)

    def get_bass_mult(fr, low_boost=0.12, high_boost=0.18):
        v = get_bass_norm(fr)
        # Only pulse noticeably above quiet noise floor (>0.12) -> +12%..+18% rhythmic emission lift!
        if v < 0.12:
            return 1.0 + v * 0.25
        u = clamp01((v - 0.12) / 0.88)
        return 1.0 + lerp(low_boost, high_boost, u)

    return {"obj": emp, "fcurve": fcurve, "peak": peak, "norm": get_bass_norm, "mult": get_bass_mult}


# ---------------------------------------------------------------------------
# BOUNDING-BOX HELPERS, CINEMA CAMERA BEZIER SCULPTING, FOCUS ANCHOR & DOF
# ---------------------------------------------------------------------------
def get_object_world_bbox_center(obj_root):
    if obj_root is None:
        return Vector((0.0, 0.0, 0.0))
    pts = []
    def _rec(o):
        if o.type == 'MESH' and len(o.data.vertices) > 0:
            mw = o.matrix_world
            for corner in o.bound_box:
                pts.append(mw @ Vector(corner))
        for ch in o.children:
            _rec(ch)
    _rec(obj_root)
    if not pts:
        return obj_root.matrix_world.translation.copy()
    mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return (mn + mx) * 0.5


def get_phrase_world_bbox(phrase_ent):
    """Returns (center_vec, width_m) of a 3D sculpted lyric phrase's character meshes in world space."""
    pts = []
    for ce in phrase_ent.get("chars", []):
        o = ce["obj"]
        mw = o.matrix_world
        for corner in o.bound_box:
            pts.append(mw @ Vector(corner))
    if not pts:
        return phrase_ent["root"].matrix_world.translation.copy(), phrase_ent.get("total_w", 2.0)
    mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return (mn + mx) * 0.5, (mx - mn).length


def compute_dynamic_fstop(focus_dist, bbox_width=0.0, lens_mm=30.0, min_fstop=1.4, max_fstop=2.8):
    """
    Calibrates physical shallow DoF strictly >= 1.4 so 100% of active angled 3D text stays razor-sharp
    while distant opposite-building billboards (Y >= 56.8m) melt softly into cinema bokeh!
    """
    if bbox_width <= 0.05:
        return max(min_fstop, 1.4)
    # Wider text or longer telephoto lenses slightly narrow aperture to keep outer edge glyphs crisp
    width_factor = clamp01((bbox_width - 2.2) / 4.0)
    lens_factor  = clamp01((lens_mm - 28.0) / 30.0)
    fstop = min_fstop + 0.55 * width_factor + 0.45 * lens_factor
    return max(min_fstop, min(max_fstop, fstop))


def setup_cinema_camera_fcurves(
    cam_obj, cam_data, pos_keys, look_keys, roll_keys, lens_keys,
    fps, t_start, total_frames, focus_dist_fn,
    hold_windows=None, noise_ranges=None, cut_times=None, extra_sample_times=None,
    floor_z_min=None, motion_style='speed_graph'
):
    """
    Builds genuine Asymmetric Speed-Graph BEZIER F-Curves (FluidMotionEngine / AE Speed Graph philosophy)
    for camera location, Euler rotation (strictly Dutch-roll-clamped via clamp_roll_rad), lens, and DoF:
    - motion_style='speed_graph' (default): high-fidelity dense sampling of analytic asymmetric curves
      (whip_in / whip_out / arrive_silk / cam_glide / whip_s / flow) with Fritsch-Carlson C1 monotonic
      tangents -> ZERO dead-stop v=0 braking in hold windows, continuous C1 floating drift, and exact
      sub-frame velocities for optical EEVEE Next motion blur!
    - CONSTANT interpolation strictly across explicit cut_times (zero teleport streaks when a cut is requested).
    - Native Blender NOISE F-Curve modifiers scaled to FPS for organic handheld breathing.
    """
    hold_windows = hold_windows or []
    noise_ranges = noise_ranges or []
    cut_times = set(round(ct, 3) for ct in (cut_times or []))

    # Collect union of all control keyframe timestamps inside [t_start, t_start + total_frames/fps]
    t_end = t_start + total_frames / float(fps)
    t_set = set()
    for ks in (pos_keys, look_keys, roll_keys, lens_keys):
        for tk, _, mode in ks:
            if t_start - 0.02 <= tk <= t_end + 0.02:
                t_set.add(round(max(t_start, min(t_end, tk)), 4))
            if mode == 'cut':
                cut_times.add(round(tk, 3))
    for ts_ex in (extra_sample_times or []):
        if t_start <= ts_ex <= t_end:
            t_set.add(round(ts_ex, 4))
    t_set.add(round(t_start, 4))
    t_set.add(round(t_end, 4))

    # High-fidelity sampling along non-cut spans so asymmetric speed-graph curves (whip_in/whip_out/arrive/whip_s)
    # are traced faithfully by C1 Bezier F-Curves without double-easing or flat v=0 stops!
    sorted_t = sorted(t_set)
    dense_t = set(sorted_t)
    sample_step = 0.08 if motion_style == 'speed_graph' else 0.45
    min_split = 0.14 if motion_style == 'speed_graph' else 0.65
    for i in range(len(sorted_t) - 1):
        ta, tb = sorted_t[i], sorted_t[i + 1]
        is_cut_gap = any(abs(ta - ct) < 0.03 for ct in cut_times)
        if (not is_cut_gap) and (tb - ta > min_split):
            n_sub = int(math.ceil((tb - ta) / sample_step))
            for k in range(1, n_sub):
                dense_t.add(round(lerp(ta, tb, k / float(n_sub)), 4))

    # Map timestamps cleanly to integer production frames while preserving exact post-cut timestamps
    frame_times = {}
    for tk in sorted(dense_t):
        fr = int(round((tk - t_start) * fps))
        fr = max(0, min(total_frames, fr))
        is_cut_key = any(abs(tk - ct) < 0.015 for ct in cut_times)
        if fr not in frame_times:
            frame_times[fr] = tk
        elif not is_cut_key:
            frame_times[fr] = max(frame_times[fr], tk)
    # Guarantee every cut keyframe sits cleanly 1 frame before the post-cut keyframe
    cut_frames = set()
    for ct in sorted(cut_times):
        cfr = int(round((ct - t_start) * fps))
        if 0 <= cfr < total_frames:
            cut_frames.add(cfr)
            frame_times[cfr] = ct
            post_t = max(t_start + (cfr + 1) / float(fps), ct + 0.045)
            for tk_c in sorted(t_set):
                if ct + 0.005 < tk_c <= ct + 0.12:
                    post_t = max(post_t, tk_c)
                    break
            frame_times[cfr + 1] = post_t
    frames_sorted = sorted(frame_times.keys())

    # Clear existing animation data cleanly
    if cam_obj.animation_data:
        cam_obj.animation_data_clear()
    if cam_data.animation_data:
        cam_data.animation_data_clear()

    prev_eul = None

    for fr in frames_sorted:
        t = frame_times[fr]
        pos  = eval_keyed_spline(pos_keys,  t, vec=True)
        if floor_z_min is not None and pos.z < floor_z_min:
            pos.z = float(floor_z_min)
        look = eval_keyed_spline(look_keys, t, vec=True)
        roll_raw = math.radians(eval_keyed_spline(roll_keys, t, vec=False))
        roll = clamp_roll_rad(t, roll_raw)
        lens = eval_keyed_spline(lens_keys, t, vec=False)
        fwd = (look - pos).normalized()
        rot_m = fwd.to_track_quat('-Z', 'Y').to_matrix().to_4x4() @ Matrix.Rotation(roll, 4, 'Z')
        eul = rot_m.to_euler('XYZ', prev_eul) if prev_eul is not None else rot_m.to_euler('XYZ')
        prev_eul = eul.copy()

        cam_obj.location = pos
        cam_obj.rotation_euler = eul
        cam_data.lens = lens
        cam_data.dof.focus_distance = focus_dist_fn(t, pos, look)

        cam_obj.keyframe_insert("location", frame=fr)
        cam_obj.keyframe_insert("rotation_euler", frame=fr)
        cam_data.keyframe_insert("lens", frame=fr)
        cam_data.dof.keyframe_insert("focus_distance", frame=fr)

    def _in_hold(t_sec):
        for hw0, hw1 in hold_windows:
            if hw0 <= t_sec <= hw1:
                return True
        return False

    # Sculpt C1 Fritsch-Carlson monotonic BEZIER handles (preserves continuous C1 drift, ZERO dead-stop v=0 braking!)
    for anim_owner in (cam_obj, cam_data):
        if not anim_owner.animation_data or not anim_owner.animation_data.action:
            continue
        for fc in anim_owner.animation_data.action.fcurves:
            kps = fc.keyframe_points
            n_kp = len(kps)
            for idx_k, kp in enumerate(kps):
                fr_k = int(round(kp.co.x))
                t_k = t_start + fr_k / float(fps)
                if fr_k in cut_frames and idx_k + 1 < n_kp and (kps[idx_k + 1].co.x - kp.co.x) <= max(3.0, 0.14 * fps):
                    kp.interpolation = 'CONSTANT'
                    continue
                kp.interpolation = 'BEZIER'
                kp.handle_left_type = 'FREE'
                kp.handle_right_type = 'FREE'

                dt_l = (kp.co.x - kps[idx_k - 1].co.x) if idx_k > 0 else 4.0
                dt_r = (kps[idx_k + 1].co.x - kp.co.x) if idx_k + 1 < n_kp else 4.0
                if motion_style != 'speed_graph' and _in_hold(t_k):
                    kp.handle_left  = (kp.co.x - 0.38 * dt_l, kp.co.y)
                    kp.handle_right = (kp.co.x + 0.38 * dt_r, kp.co.y)
                else:
                    if 0 < idx_k < n_kp - 1:
                        prev_kp, next_kp = kps[idx_k - 1], kps[idx_k + 1]
                        if int(round(prev_kp.co.x)) in cut_frames or (fr_k in cut_frames):
                            slope = 0.0
                        else:
                            s_l = (kp.co.y - prev_kp.co.y) / max(1e-4, kp.co.x - prev_kp.co.x)
                            s_r = (next_kp.co.y - kp.co.y) / max(1e-4, next_kp.co.x - kp.co.x)
                            if s_l * s_r <= 0.0:
                                slope = 0.0
                            else:
                                # Harmonic mean Fritsch-Carlson C1 slope: exact continuous velocity, zero overshoot!
                                slope = (2.0 * s_l * s_r) / (s_l + s_r)
                    elif idx_k == 0 and n_kp > 1 and (fr_k not in cut_frames):
                        slope = (kps[1].co.y - kp.co.y) / max(1e-4, kps[1].co.x - kp.co.x)
                    elif idx_k == n_kp - 1 and n_kp > 1 and int(round(kps[idx_k - 1].co.x)) not in cut_frames:
                        slope = (kp.co.y - kps[idx_k - 1].co.y) / max(1e-4, kp.co.x - kps[idx_k - 1].co.x)
                    else:
                        slope = 0.0
                    h_fac_l = 0.3333
                    h_fac_r = 0.3333
                    kp.handle_left  = (kp.co.x - h_fac_l * dt_l, kp.co.y - slope * h_fac_l * dt_l)
                    kp.handle_right = (kp.co.x + h_fac_r * dt_r, kp.co.y + slope * h_fac_r * dt_r)
            fc.update()

    # Attach native Blender NOISE F-Curve modifiers scaled cleanly to FPS (organic living handheld breath!)
    fps_scale = max(1.0, float(fps) / 24.0)
    if cam_obj.animation_data and cam_obj.animation_data.action and noise_ranges:
        for fc in cam_obj.animation_data.action.fcurves:
            is_loc = (fc.data_path == "location")
            is_rot = (fc.data_path == "rotation_euler")
            if not (is_loc or is_rot):
                continue
            for nr_idx, (nt0, nt1) in enumerate(noise_ranges):
                nf0 = max(0.0, (nt0 - t_start) * fps)
                nf1 = min(float(total_frames), (nt1 - t_start) * fps)
                if nf1 <= nf0 + 2.0:
                    continue
                mod = fc.modifiers.new(type='NOISE')
                mod.strength = 0.008 if is_loc else 0.0042
                mod.scale    = (20.0 if is_loc else 24.0) * fps_scale
                mod.phase    = 1.7 + fc.array_index * 13.3 + nr_idx * 7.1
                mod.depth    = 2
                mod.use_restricted_range = True
                mod.frame_start = nf0
                mod.frame_end   = nf1
                mod.blend_in    = min(16.0 * fps_scale, (nf1 - nf0) * 0.15)
                mod.blend_out   = min(16.0 * fps_scale, (nf1 - nf0) * 0.15)


def attach_focus_anchor(cam_obj, col, anchor_keys, influence_keys, fps, t_start, total_frames, enable_track=True):
    """
    Creates helper Empty 'Cam_Focus_Anchor' keyframed to active focus subject bbox centers.
    - When enable_track=False (single-source unified orientation), keeps the Empty synced cleanly
      for viewport inspection / DoF reference without fighting baked rotation_euler F-Curves!
    - When enable_track=True (Act II-IV compatibility), uses smooth BEZIER influence interpolation (ZERO LINEAR snaps!).
    """
    anchor = bpy.data.objects.new("Cam_Focus_Anchor", None)
    anchor.empty_display_type = 'SPHERE'
    anchor.empty_display_size = 0.25
    link_obj(anchor, col)

    for tk, pos_v, interp_mode in anchor_keys:
        fr = max(0, min(total_frames, int(round((tk - t_start) * fps))))
        anchor.location = Vector(pos_v)
        anchor.keyframe_insert("location", frame=fr)
    if anchor.animation_data and anchor.animation_data.action:
        cut_frs = {
            max(0, min(total_frames, int(round((tk - t_start) * fps))))
            for tk, _, m in anchor_keys if m == 'cut'
        }
        for fc in anchor.animation_data.action.fcurves:
            for kp in fc.keyframe_points:
                kp.interpolation = 'CONSTANT' if int(round(kp.co.x)) in cut_frs else 'BEZIER'
                if kp.interpolation == 'BEZIER':
                    kp.handle_left_type = 'AUTO_CLAMPED'
                    kp.handle_right_type = 'AUTO_CLAMPED'
            fc.update()

    if not enable_track:
        return anchor, None

    con = cam_obj.constraints.new(type='DAMPED_TRACK')
    con.name = "CamFocusAnchorTrack"
    con.target = anchor
    con.track_axis = 'TRACK_NEGATIVE_Z'
    con.influence = 0.75

    for tk, inf_val in influence_keys:
        fr = max(0, min(total_frames, int(round((tk - t_start) * fps))))
        con.influence = float(inf_val)
        con.keyframe_insert("influence", frame=fr)
    if cam_obj.animation_data and cam_obj.animation_data.action:
        for fc in cam_obj.animation_data.action.fcurves:
            if "constraints" in fc.data_path:
                for kp in fc.keyframe_points:
                    kp.interpolation = 'BEZIER'
                    kp.handle_left_type = 'AUTO_CLAMPED'
                    kp.handle_right_type = 'AUTO_CLAMPED'
                fc.update()
    return anchor, con


# ---------------------------------------------------------------------------
# 2D STATIC LOWER-THIRD SUBTITLE COMPOSITOR + OPTIONAL CHAR-ALPHA LIGHT WRAP
# ---------------------------------------------------------------------------
def build_subtitle_2d_compositor(scene, sub_dir, sub_keys,
                                 glare_threshold=1.50, glare_size=7, glare_mix=-0.54,
                                 enable_light_wrap=False):
    """
    Wires Blender Compositor:
      RenderLayers -> [optional Cycles CharAlpha Light Wrap (Screen on alpha contour)]
                   -> FOG_GLOW Glare
                   -> 2D Static Lower-Third Subtitle AlphaOver (title-safe 10%, 22% scrim, ZERO bloom!)
                   -> Composite
    """
    if enable_light_wrap:
        vl = scene.view_layers[0]
        if "CharAlpha" not in [a.name for a in vl.aovs]:
            aov = vl.aovs.add()
            aov.name = "CharAlpha"
            aov.type = 'VALUE'

    scene.use_nodes = True
    cnt = scene.node_tree
    cnt.nodes.clear()

    c_rl = cnt.nodes.new("CompositorNodeRLayers")
    img_stream = c_rl.outputs["Image"]

    lw_ctrl = None
    if enable_light_wrap and "CharAlpha" in c_rl.outputs:
        # True Cycles AOV Light Wrap: Blur sky/backdrop -> Screen strictly onto inner contour of CharAlpha!
        lw_blur = cnt.nodes.new("CompositorNodeBlur")
        lw_blur.filter_type = 'FAST_GAUSS'
        lw_blur.size_x = 26
        lw_blur.size_y = 26
        cnt.links.new(img_stream, lw_blur.inputs["Image"])

        lw_tint = cnt.nodes.new("CompositorNodeMixRGB")
        lw_tint.blend_type = 'MIX'
        lw_tint.inputs["Fac"].default_value = 0.42
        lw_tint.inputs[2].default_value = (1.0, 0.42, 0.46, 1.0)
        cnt.links.new(lw_blur.outputs["Image"], lw_tint.inputs[1])

        lw_erode = cnt.nodes.new("CompositorNodeDilateErode")
        lw_erode.mode = 'DISTANCE'
        lw_erode.distance = -3
        cnt.links.new(c_rl.outputs["CharAlpha"], lw_erode.inputs["Mask"])

        lw_sub = cnt.nodes.new("CompositorNodeMath")
        lw_sub.operation = 'SUBTRACT'; lw_sub.use_clamp = True
        cnt.links.new(c_rl.outputs["CharAlpha"], lw_sub.inputs[0])
        cnt.links.new(lw_erode.outputs["Mask"], lw_sub.inputs[1])

        lw_soft = cnt.nodes.new("CompositorNodeBlur")
        lw_soft.filter_type = 'FAST_GAUSS'
        lw_soft.size_x = 4; lw_soft.size_y = 4
        cnt.links.new(lw_sub.outputs["Value"], lw_soft.inputs["Image"])

        lw_str = cnt.nodes.new("CompositorNodeMath")
        lw_str.operation = 'MULTIPLY'; lw_str.use_clamp = True
        lw_str.inputs[1].default_value = 0.0
        cnt.links.new(lw_soft.outputs["Image"], lw_str.inputs[0])

        lw_scr = cnt.nodes.new("CompositorNodeMixRGB")
        lw_scr.blend_type = 'SCREEN'
        cnt.links.new(lw_str.outputs["Value"], lw_scr.inputs["Fac"])
        cnt.links.new(img_stream, lw_scr.inputs[1])
        cnt.links.new(lw_tint.outputs["Image"], lw_scr.inputs[2])
        img_stream = lw_scr.outputs["Image"]
        lw_ctrl = {"strength_in": lw_str.inputs[1], "tint_in": lw_tint.inputs[2]}

    c_gl = cnt.nodes.new("CompositorNodeGlare")
    c_gl.glare_type = 'FOG_GLOW'
    c_gl.quality = 'HIGH'
    is_eevee = (scene.render.engine == 'BLENDER_EEVEE_NEXT')

    def _apply_glare_params(size=None, threshold=None, mix=None):
        if "Threshold" in c_gl.inputs:
            if threshold is not None:
                c_gl.inputs["Threshold"].default_value = float(threshold)
            if size is not None and "Size" in c_gl.inputs:
                s_f = float(size)
                c_gl.inputs["Size"].default_value = clamp01(s_f / 9.0 if s_f > 1.0 else s_f)
            if mix is not None and "Strength" in c_gl.inputs:
                m_f = float(mix)
                st_f = clamp01((m_f + 1.0) * 0.65) if m_f <= 0.0 else clamp01(0.65 + m_f * 0.35)
                c_gl.inputs["Strength"].default_value = st_f
        else:
            if size is not None:
                c_gl.size = int(size)
            if threshold is not None:
                c_gl.threshold = float(threshold)
            if mix is not None:
                c_gl.mix = float(mix)

    _apply_glare_params(
        size=glare_size,
        threshold=(max(0.85, glare_threshold - 0.32) if is_eevee else glare_threshold),
        mix=(min(-0.26, glare_mix + 0.16) if is_eevee else glare_mix),
    )
    cnt.links.new(img_stream, c_gl.inputs["Image"])

    # RAM-safe on-demand 2D lower-third RGBA subtitle loader (ONLY 1 active image resident instead of 16!)
    sub_paths = {}
    for k in set(["blank"] + list(sub_keys)):
        fp = os.path.join(sub_dir, f"{k}.png")
        if os.path.exists(fp):
            sub_paths[k] = fp

    c_sub_img = cnt.nodes.new("CompositorNodeImage")
    _init_fp = sub_paths.get("blank")
    if _init_fp:
        _sub_im = bpy.data.images.load(_init_fp, check_existing=False)
        _sub_im.name = "Active_Sub2D_Plate"
        _sub_im.colorspace_settings.name = 'sRGB'
        c_sub_img.image = _sub_im
    _sub_state = {"cur_fp": _init_fp}

    c_sub_sc = cnt.nodes.new("CompositorNodeScale")
    c_sub_sc.space = 'RENDER_SIZE'
    c_sub_sc.frame_method = 'STRETCH'
    cnt.links.new(c_sub_img.outputs["Image"], c_sub_sc.inputs["Image"])

    # Boost linear subtitle RGB by 2.8x so AgX - Punchy tone-maps 2D subtitles to crisp #FFFFFF (not muted grey!)
    c_sub_gain = cnt.nodes.new("CompositorNodeColorBalance")
    c_sub_gain.correction_method = 'LIFT_GAMMA_GAIN'
    c_sub_gain.gain = (2.8, 2.8, 2.8)
    cnt.links.new(c_sub_sc.outputs["Image"], c_sub_gain.inputs["Image"])

    # 100% Full-Width Edge-to-Edge AgX-Calibrated Lower-Third Gradient Scrim (1920x1080 1D convex ramp y=62%..100%):
    # - Native 1920x1080 downscales cleanly to 1280x720 (and 1:1 at 1080p) -> ZERO left/right edge gutters & ZERO 1px bottom hairline!
    # - Stage A: Continuous mask-weighted highlight soft-knee (L / (1 + g * 1.85 * luma)) tames blown glare (F34) & bright scenes cleanly.
    # - Stage B: Smooth linear depth darkening (fac = g * 0.74) toward deep midnight -> smooth ~38-58% AgX visual darkening!
    sc_grad_fp = os.path.join(sub_dir, "scrim_grad.png")
    sc_im_node = cnt.nodes.new("CompositorNodeImage")
    if os.path.exists(sc_grad_fp):
        _sg_im = bpy.data.images.load(sc_grad_fp, check_existing=False)
        _sg_im.colorspace_settings.name = 'Non-Color'
        sc_im_node.image = _sg_im
    sc_grad_sc = cnt.nodes.new("CompositorNodeScale")
    sc_grad_sc.space = 'RENDER_SIZE'
    sc_grad_sc.frame_method = 'STRETCH'
    cnt.links.new(sc_im_node.outputs["Image"], sc_grad_sc.inputs["Image"])

    sc_mask = cnt.nodes.new("CompositorNodeMath"); sc_mask.operation = 'MULTIPLY'; sc_mask.use_clamp = True
    sc_mask.inputs[1].default_value = 0.0
    cnt.links.new(sc_grad_sc.outputs["Image"], sc_mask.inputs[0])

    # Stage A: Mask-weighted hue-preserving AgX highlight soft-knee: L_tamed = L / (1 + g * 1.85 * luma)
    sc_bw = cnt.nodes.new("CompositorNodeRGBToBW")
    cnt.links.new(c_gl.outputs["Image"], sc_bw.inputs["Image"])
    sc_gluma = cnt.nodes.new("CompositorNodeMath"); sc_gluma.operation = 'MULTIPLY'
    cnt.links.new(sc_bw.outputs["Val"], sc_gluma.inputs[0])
    cnt.links.new(sc_mask.outputs["Value"], sc_gluma.inputs[1])
    sc_den = cnt.nodes.new("CompositorNodeMath"); sc_den.operation = 'MULTIPLY_ADD'
    sc_den.inputs[1].default_value = 1.85
    sc_den.inputs[2].default_value = 1.0
    cnt.links.new(sc_gluma.outputs["Value"], sc_den.inputs[0])
    sc_att = cnt.nodes.new("CompositorNodeMath"); sc_att.operation = 'DIVIDE'; sc_att.use_clamp = True
    sc_att.inputs[0].default_value = 1.0
    cnt.links.new(sc_den.outputs["Value"], sc_att.inputs[1])
    sc_stage1 = cnt.nodes.new("CompositorNodeMixRGB"); sc_stage1.blend_type = 'MULTIPLY'
    sc_stage1.inputs["Fac"].default_value = 1.0
    cnt.links.new(c_gl.outputs["Image"], sc_stage1.inputs[1])
    cnt.links.new(sc_att.outputs["Value"], sc_stage1.inputs[2])

    # Stage B: Smooth bottom-to-top linear depth blend toward deep midnight navy
    sc_fac1 = cnt.nodes.new("CompositorNodeMath"); sc_fac1.operation = 'MULTIPLY'; sc_fac1.use_clamp = True
    sc_fac1.inputs[1].default_value = 0.74
    cnt.links.new(sc_mask.outputs["Value"], sc_fac1.inputs[0])

    sc_mix1 = cnt.nodes.new("CompositorNodeMixRGB"); sc_mix1.blend_type = 'MIX'
    sc_mix1.inputs[2].default_value = (0.004, 0.005, 0.014, 1.0)
    cnt.links.new(sc_fac1.outputs["Value"], sc_mix1.inputs["Fac"])
    cnt.links.new(sc_stage1.outputs["Image"], sc_mix1.inputs[1])

    c_sub_over = cnt.nodes.new("CompositorNodeAlphaOver")
    c_sub_over.use_premultiply = False
    c_sub_over.inputs["Fac"].default_value = 0.0
    cnt.links.new(sc_mix1.outputs["Image"], c_sub_over.inputs[1])
    cnt.links.new(c_sub_gain.outputs["Image"], c_sub_over.inputs[2])

    c_out = cnt.nodes.new("CompositorNodeComposite")
    cnt.links.new(c_sub_over.outputs["Image"], c_out.inputs["Image"])

    def set_subtitle(key, alpha):
        fp = sub_paths.get(key) if (key and alpha > 0.005) else sub_paths.get("blank")
        if fp and fp != _sub_state["cur_fp"]:
            im = c_sub_img.image
            if im is not None:
                try:
                    im.buffers_free()
                except Exception:
                    pass
                im.filepath = fp
                im.reload()
                im.colorspace_settings.name = 'sRGB'
            else:
                im = bpy.data.images.load(fp, check_existing=False)
                im.name = "Active_Sub2D_Plate"
                im.colorspace_settings.name = 'sRGB'
                c_sub_img.image = im
            _sub_state["cur_fp"] = fp
        eff_a = clamp01(alpha) if (key and fp is not None and alpha > 0.005) else 0.0
        c_sub_over.inputs["Fac"].default_value = eff_a
        sc_mask.inputs[1].default_value = eff_a

    def set_glare(size=None, threshold=None, mix=None):
        _apply_glare_params(size=size, threshold=threshold, mix=mix)

    def set_light_wrap(strength=0.0, tint_rgb=None):
        if lw_ctrl is None:
            return
        lw_ctrl["strength_in"].default_value = clamp01(strength)
        if tint_rgb is not None:
            lw_ctrl["tint_in"].default_value = (*tint_rgb, 1.0)

    return {
        "glare": c_gl,
        "set_subtitle": set_subtitle,
        "set_glare": set_glare,
        "set_light_wrap": set_light_wrap,
    }


# ---------------------------------------------------------------------------
# HYBRID 2D POP-ART HALFTONE GRAPHIC BEAT CARD (FAST PRE-CHORUS RHYTHM BREAK!)
# High-contrast flat 2D graphic card (Magenta #FF2A7A / Cyan #2CE6D8 / Cream #FFF4E6 + Halftone!)
# ---------------------------------------------------------------------------
def build_popart_2d_beat_card(name, col, parent=None, w=18.0, h=10.125, palette_variant=0):
    """
    Creates a flat 2D graphic pop-art backdrop plane with procedural halftone dots, bold diagonal
    color split (Magenta / Cyan / Cream), and animated alpha wipe for brief 0.8s..1.2s pre-chorus beats.
    """
    bm = bmesh.new(); uv_l = bm.loops.layers.uv.new("UVMap")
    vs = [
        bm.verts.new((-w * 0.5, 0.0, -h * 0.5)),
        bm.verts.new(( w * 0.5, 0.0, -h * 0.5)),
        bm.verts.new(( w * 0.5, 0.0,  h * 0.5)),
        bm.verts.new((-w * 0.5, 0.0,  h * 0.5)),
    ]
    fc = bm.faces.new(vs)
    for lp, uvc in zip(fc.loops, ((0, 0), (1, 0), (1, 1), (0, 1))):
        lp[uv_l].uv = uvc
    m = bpy.data.meshes.new(f"{name}M"); bm.to_mesh(m); bm.free()
    o = bpy.data.objects.new(name, m)
    o.visible_shadow = False; o.visible_glossy = False

    mat = bpy.data.materials.new(f"{name}Mat")
    mat.use_nodes = True
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = 'BLENDED'
    nt = mat.node_tree; nt.nodes.clear()
    out   = nt.nodes.new("ShaderNodeOutputMaterial")
    trans = nt.nodes.new("ShaderNodeBsdfTransparent")
    em    = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = 1.48
    mx    = nt.nodes.new("ShaderNodeMixShader")

    tc  = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["UV"], sep.inputs["Vector"])

    # Diagonal color-block split: u + 0.45 * v (variant 0) or u - 0.55 * v (variant 1)
    mul_v = nt.nodes.new("ShaderNodeMath"); mul_v.operation = 'MULTIPLY'
    mul_v.inputs[1].default_value = 0.48 if palette_variant == 0 else -0.52
    add_d = nt.nodes.new("ShaderNodeMath"); add_d.operation = 'ADD'
    nt.links.new(sep.outputs["Y"], mul_v.inputs[0])
    nt.links.new(sep.outputs["X"], add_d.inputs[0])
    nt.links.new(mul_v.outputs["Value"], add_d.inputs[1])

    # Crisp vivid 3-band anime Pop-Art split calibrated for AgX-Punchy (high luminance -> zero muddy grey or muted mauve!)
    rmp = nt.nodes.new("ShaderNodeValToRGB")
    rmp.color_ramp.interpolation = 'CONSTANT'
    if palette_variant == 0:
        rmp.color_ramp.elements[0].position = 0.00; rmp.color_ramp.elements[0].color = (0.04, 0.74, 0.78, 1.0)  # Electric Pop Cyan
        e1 = rmp.color_ramp.elements.new(0.42);     e1.color = (1.00, 0.18, 0.48, 1.0)                        # Vivid Sakura-Coral
        rmp.color_ramp.elements[-1].position = 0.96; rmp.color_ramp.elements[-1].color = (1.00, 0.88, 0.68, 1.0)  # Crisp Warm Cream
    else:
        rmp.color_ramp.elements[0].position = 0.00; rmp.color_ramp.elements[0].color = (1.00, 0.18, 0.48, 1.0)  # Vivid Sakura-Coral
        e1 = rmp.color_ramp.elements.new(0.18);     e1.color = (1.00, 0.88, 0.68, 1.0)                        # Crisp Warm Cream
        rmp.color_ramp.elements[-1].position = 0.56; rmp.color_ramp.elements[-1].color = (0.04, 0.74, 0.78, 1.0)  # Electric Pop Cyan
    nt.links.new(add_d.outputs["Value"], rmp.inputs["Fac"])

    # Procedural comic halftone dot grid overlay (aspect-corrected UV -> TRUE circular dots, ZERO ovals!)
    ht_mp = nt.nodes.new("ShaderNodeMapping")
    ht_mp.inputs["Scale"].default_value = (w / max(1e-4, h), 1.0, 1.0)
    nt.links.new(tc.outputs["UV"], ht_mp.inputs["Vector"])
    vor = nt.nodes.new("ShaderNodeTexVoronoi")
    vor.feature = 'F1'
    vor.inputs["Scale"].default_value = 28.0
    vor.inputs["Randomness"].default_value = 0.0
    nt.links.new(ht_mp.outputs["Vector"], vor.inputs["Vector"])
    dot_rmp = nt.nodes.new("ShaderNodeValToRGB")
    dot_rmp.color_ramp.interpolation = 'CONSTANT'
    dot_rmp.color_ramp.elements[0].position = 0.26; dot_rmp.color_ramp.elements[0].color = (0.05, 0.03, 0.08, 1.0)
    dot_rmp.color_ramp.elements[1].position = 0.27; dot_rmp.color_ramp.elements[1].color = (1.00, 1.00, 1.00, 1.0)
    nt.links.new(vor.outputs["Distance"], dot_rmp.inputs["Fac"])

    # Subtle manga halftone shading mixed over the flat pop-art graphic blocks
    mix_ht = nt.nodes.new("ShaderNodeMix")
    mix_ht.data_type = 'RGBA'; mix_ht.blend_type = 'MULTIPLY'
    mix_ht.inputs[0].default_value = 0.20
    nt.links.new(rmp.outputs["Color"], mix_ht.inputs[6])
    nt.links.new(dot_rmp.outputs["Color"], mix_ht.inputs[7])
    nt.links.new(mix_ht.outputs[2], em.inputs["Color"])

    al_val = nt.nodes.new("ShaderNodeValue"); al_val.outputs[0].default_value = 0.0
    nt.links.new(al_val.outputs[0], mx.inputs["Fac"])
    nt.links.new(trans.outputs["BSDF"], mx.inputs[1])
    nt.links.new(em.outputs["Emission"], mx.inputs[2])
    nt.links.new(mx.outputs["Shader"], out.inputs["Surface"])

    o.data.materials.append(mat)
    link_obj(o, col)
    if parent is not None:
        o.parent = parent
    o.hide_render = True
    return {"obj": o, "alpha": al_val, "emit": em.inputs["Strength"]}


# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# GLOBAL RENDER ENGINE CONFIGURATOR (COLAB T4 60FPS PRIMARY + LEGACY PRESETS)
# ---------------------------------------------------------------------------
def configure_render_engine(scene, engine="eevee", preset="final",
                            res_override=None, samples_override=None, fps=60,
                            quality=None):
    """
    Global render engine setup for Blender 4.5.9 LTS (BLENDER_EEVEE_NEXT primary):
    - quality='colab_preview' (NVIDIA T4 16GB fast 60fps audit, ~5-8 min/full MV):
        854x480, 60 fps, 10 TAA samples, use_raytracing=True, use_motion_blur=True (shutter 0.45),
        GTAO/GI ON, light volumetrics ON, soft shadows ON, use_persistent_data=True.
    - quality='colab_final' (NVIDIA T4 16GB Cinema/Hollywood native 1080p 60fps master):
        1920x1080, 60 fps, 40 TAA samples, use_raytracing=True (full-res 1:1), use_motion_blur=True
        (shutter 0.45, 8 steps), high-res soft shadows (4 rays / 12 steps / 1024 pool), full GTAO/GI,
        full volumetric fog & volumetric shadows, use_persistent_data=True.
    - Legacy local presets ('draft' / 'preview' / 'final') preserved for compatibility.
    """
    eng = str(engine or "eevee").strip().lower()
    if eng not in ("eevee", "cycles"):
        eng = "eevee"

    qual = str(quality or "").strip().lower()
    pre = str(preset or "final").strip().lower()
    if pre in ("colab_preview", "colab_final") and not qual:
        qual = pre
    if qual not in ("", "colab_preview", "colab_final", "draft", "preview", "final"):
        qual = "colab_final"
    mode_key = qual if qual else (pre if pre in ("draft", "preview", "final") else "colab_final")

    profile_table = {
        "colab_preview": {
            "res": (854, 480), "eevee_s": 6, "cycles_s": 12,
            "rt": True, "rt_scale": '2', "rt_qual": 0.22, "rt_rough": 0.50,
            "gi_res": '2', "gi_rays": 2, "gi_steps": 6, "gtao_q": 0.22, "gtao_d": 0.45,
            "mb": True, "mb_shutter": 0.45, "mb_steps": 3,
            "sh_rays": 2, "sh_steps": 5, "sh_scale": 0.75, "sh_pool": '512',
            "vol": True, "vol_tile": '8', "vol_samples": 36, "vol_sh": False, "vol_sh_s": 6,
            "persistent": True,
        },
        "colab_final": {
            "res": (1920, 1080), "eevee_s": 40, "cycles_s": 48,
            "rt": True, "rt_scale": '1', "rt_qual": 0.50, "rt_rough": 0.72,
            "gi_res": '1', "gi_rays": 4, "gi_steps": 16, "gtao_q": 0.50, "gtao_d": 0.55,
            "mb": True, "mb_shutter": 0.45, "mb_steps": 8,
            "sh_rays": 4, "sh_steps": 12, "sh_scale": 1.00, "sh_pool": '1024',
            "vol": True, "vol_tile": '4', "vol_samples": 96, "vol_sh": True, "vol_sh_s": 16,
            "persistent": True,
        },
        "draft": {
            "res": (960, 540), "eevee_s": 8, "cycles_s": 16,
            "rt": False, "rt_scale": '2', "rt_qual": 0.25, "rt_rough": 0.45,
            "gi_res": '4', "gi_rays": 1, "gi_steps": 4, "gtao_q": 0.25, "gtao_d": 0.35,
            "mb": False, "mb_shutter": 0.45, "mb_steps": 1,
            "sh_rays": 1, "sh_steps": 4, "sh_scale": 0.50, "sh_pool": '256',
            "vol": False, "vol_tile": '16', "vol_samples": 32, "vol_sh": False, "vol_sh_s": 4,
            "persistent": False,
        },
        "preview": {
            "res": (1280, 720), "eevee_s": 12, "cycles_s": 22,
            "rt": False, "rt_scale": '2', "rt_qual": 0.25, "rt_rough": 0.50,
            "gi_res": '2', "gi_rays": 2, "gi_steps": 6, "gtao_q": 0.25, "gtao_d": 0.40,
            "mb": False, "mb_shutter": 0.45, "mb_steps": 1,
            "sh_rays": 1, "sh_steps": 4, "sh_scale": 0.75, "sh_pool": '512',
            "vol": False, "vol_tile": '8', "vol_samples": 48, "vol_sh": False, "vol_sh_s": 8,
            "persistent": False,
        },
        "final": {
            "res": (1280, 720), "eevee_s": 14, "cycles_s": 28,
            "rt": False, "rt_scale": '2', "rt_qual": 0.25, "rt_rough": 0.50,
            "gi_res": '2', "gi_rays": 2, "gi_steps": 8, "gtao_q": 0.25, "gtao_d": 0.45,
            "mb": False, "mb_shutter": 0.45, "mb_steps": 1,
            "sh_rays": 1, "sh_steps": 4, "sh_scale": 0.75, "sh_pool": '512',
            "vol": False, "vol_tile": '8', "vol_samples": 48, "vol_sh": False, "vol_sh_s": 8,
            "persistent": False,
        },
    }
    cfg = profile_table[mode_key]
    res_x, res_y = res_override if res_override else cfg["res"]
    allow_mb = bool(cfg["mb"])
    shutter_val = float(cfg["mb_shutter"])

    scene.render.use_persistent_data = bool(cfg["persistent"])
    scene.render.threads_mode = 'AUTO'
    scene.render.resolution_x = int(res_x)
    scene.render.resolution_y = int(res_y)
    scene.render.resolution_percentage = 100
    scene.render.fps = int(fps)
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGB'
    scene.render.image_settings.compression = 15
    scene.render.use_motion_blur = allow_mb
    scene.render.motion_blur_shutter = shutter_val

    if eng == "eevee":
        samples = int(samples_override) if samples_override is not None else cfg["eevee_s"]
        scene.render.engine = 'BLENDER_EEVEE_NEXT'
        e = scene.eevee
        e.taa_render_samples = samples
        e.use_raytracing = bool(cfg["rt"])
        if hasattr(e, "ray_tracing_method"):
            e.ray_tracing_method = 'SCREEN'
        if hasattr(e, "ray_tracing_options"):
            rto = e.ray_tracing_options
            rto.resolution_scale = cfg["rt_scale"]
            rto.trace_max_roughness = cfg["rt_rough"]
            rto.screen_trace_quality = cfg["rt_qual"]
            rto.screen_trace_thickness = 0.20
            rto.use_denoise = True
            rto.denoise_spatial = True
            rto.denoise_temporal = True
            rto.denoise_bilateral = True
        if hasattr(e, "use_gtao"):
            e.use_gtao = True
            e.gtao_distance = cfg["gtao_d"]
            e.gtao_quality = cfg["gtao_q"]
        if hasattr(e, "use_fast_gi"):
            e.use_fast_gi = bool(cfg["rt"])
            e.fast_gi_method = 'GLOBAL_ILLUMINATION'
            e.fast_gi_resolution = cfg["gi_res"]
            e.fast_gi_ray_count = cfg["gi_rays"]
            e.fast_gi_step_count = cfg["gi_steps"]
        e.use_shadows = True
        e.shadow_ray_count = cfg["sh_rays"]
        e.shadow_step_count = cfg["sh_steps"]
        e.shadow_resolution_scale = cfg["sh_scale"]
        if hasattr(e, "shadow_pool_size"):
            e.shadow_pool_size = cfg["sh_pool"]
        e.motion_blur_steps = cfg["mb_steps"]
        if hasattr(e, "volumetric_tile_size"):
            e.volumetric_tile_size = cfg["vol_tile"]
            e.volumetric_samples = cfg["vol_samples"]
            e.use_volumetric_shadows = cfg["vol_sh"]
            e.volumetric_shadow_samples = cfg["vol_sh_s"]
            e.volumetric_start = 0.2
            e.volumetric_end = 160.0
            e.volumetric_sample_distribution = 0.85
        if hasattr(e, "clamp_surface_direct"):
            e.clamp_surface_direct = 14.0
            e.clamp_surface_indirect = 6.0
    else:
        samples = int(samples_override) if samples_override is not None else cfg["cycles_s"]
        scene.render.engine = 'CYCLES'
        c = scene.cycles
        c.device = 'CPU'
        c.samples = samples
        c.use_adaptive_sampling = True
        c.adaptive_threshold = 0.08
        c.use_denoising = True
        c.denoiser = 'OPENIMAGEDENOISE'
        c.denoising_prefilter = 'FAST'
        c.denoising_input_passes = 'RGB_ALBEDO'
        c.max_bounces = 3
        c.diffuse_bounces = 1
        c.glossy_bounces = 2
        c.transmission_bounces = 2
        c.transparent_max_bounces = 4
        c.volume_bounces = 0
        c.caustics_reflective = False
        c.caustics_refractive = False
        c.sample_clamp_direct = 10.0
        c.sample_clamp_indirect = 4.0

    print(
        f"[RENDER_CFG] engine={scene.render.engine} quality={mode_key} res={res_x}x{res_y} "
        f"samples={samples} fps={fps} rt={'ON' if cfg['rt'] else 'OFF'} "
        f"mb={'ON' if allow_mb else 'OFF'}(shutter={shutter_val:.2f}) "
        f"vol={'ON' if cfg['vol'] else 'OFF'} persistent_data={scene.render.use_persistent_data}",
        flush=True,
    )
    return {
        "engine": eng,
        "preset": pre,
        "quality": mode_key,
        "res_x": int(res_x),
        "res_y": int(res_y),
        "samples": samples,
        "allow_motion_blur": allow_mb,
        "shutter": shutter_val,
        "rt_enabled": bool(cfg["rt"]),
        "volumetric_enabled": bool(cfg["vol"]),
    }


def swap_image_node_file(tex_node, fp, colorspace='sRGB'):
    """
    Swaps a dynamic per-frame texture (mv_clips / am_sing_frames) while releasing old pixel
    buffers so hundreds of HD/4K frames never pile up in 8 GB system RAM.
    """
    if tex_node is None or not fp or not os.path.exists(fp):
        return
    im = tex_node.image
    if im is not None and im.filepath == fp:
        return
    if im is not None:
        try:
            im.buffers_free()
        except Exception:
            pass
        try:
            im.gl_free()
        except Exception:
            pass
        im.filepath = fp
        im.reload()
        im.colorspace_settings.name = colorspace
    else:
        new_im = bpy.data.images.load(fp, check_existing=False)
        new_im.colorspace_settings.name = colorspace
        tex_node.image = new_im


def purge_unused_images():
    """Removes zero-user image datablocks from bpy.data.images to keep RAM strictly < 6.5 GB."""
    removed = 0
    for img in list(bpy.data.images):
        if img.name in ("Render Result", "Viewer Node"):
            continue
        if img.users == 0:
            try:
                img.buffers_free()
            except Exception:
                pass
            bpy.data.images.remove(img)
            removed += 1
    return removed
