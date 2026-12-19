import bpy
import bmesh
import math
import os
import random
from mathutils import Vector, Matrix

from world import (
    clamp01, lerp, smootherstep,
    link_obj, set_smooth, make_pbr_mat,
    add_reflection_plane, import_cc0_model,
)


# ===========================================================================
# SHARED GEOMETRY & EEVEE-NEXT SHADER HELPERS (ZERO DITHERED, SHADOW-BYPASS!)
# ===========================================================================
def _add_box(bm, cx, cy, cz, sx, sy, sz, rot_x=0.0, rot_y=0.0, rot_z=0.0):
    m = (
        Matrix.Translation((cx, cy, cz))
        @ Matrix.Rotation(rot_z, 4, 'Z')
        @ Matrix.Rotation(rot_y, 4, 'Y')
        @ Matrix.Rotation(rot_x, 4, 'X')
        @ Matrix.Diagonal((sx, sy, sz, 1.0))
    )
    bmesh.ops.create_cube(bm, size=1.0, matrix=m)


def _add_ring_mesh(name, r_in, r_out, depth, segs=96, arc_start=0.0, arc_end=math.tau):
    """Creates a clean beveled thick 3D circular ring / arc lying in the X-Z plane (extruded along Y)."""
    bm = bmesh.new()
    is_full = (abs((arc_end - arc_start) - math.tau) < 1e-4)
    n_steps = segs if is_full else max(8, segs)
    ring_verts = []
    half_d = depth * 0.5
    for i in range(n_steps if is_full else n_steps + 1):
        ang = arc_start + (arc_end - arc_start) * (i / float(n_steps))
        ca, sa = math.cos(ang), math.sin(ang)
        v_fi = bm.verts.new((r_in * ca,  -half_d, r_in * sa))
        v_fo = bm.verts.new((r_out * ca, -half_d, r_out * sa))
        v_bo = bm.verts.new((r_out * ca,  half_d, r_out * sa))
        v_bi = bm.verts.new((r_in * ca,   half_d, r_in * sa))
        ring_verts.append((v_fi, v_fo, v_bo, v_bi))

    cnt = len(ring_verts)
    limit = cnt if is_full else cnt - 1
    for i in range(limit):
        a = ring_verts[i]
        b = ring_verts[(i + 1) % cnt]
        bm.faces.new((a[0], a[1], b[1], b[0]))  # front (-Y)
        bm.faces.new((a[1], a[2], b[2], b[1]))  # outer rim
        bm.faces.new((a[2], a[3], b[3], b[2]))  # back (+Y)
        bm.faces.new((a[3], a[0], b[0], b[3]))  # inner rim
    if not is_full:
        a0 = ring_verts[0]
        a1 = ring_verts[-1]
        bm.faces.new((a0[3], a0[2], a0[1], a0[0]))
        bm.faces.new((a1[0], a1[1], a1[2], a1[3]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    m = bpy.data.meshes.new(name)
    bm.to_mesh(m); bm.free()
    set_smooth(m)
    return m


def _make_beveled_box(name, loc, size, mat, col, parent=None, bev_w=0.025):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Diagonal((size[0], size[1], size[2], 1.0)))
    bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bev_w, segments=2, affect='EDGES', clamp_overlap=True)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    m = bpy.data.meshes.new(name + "M"); bm.to_mesh(m); bm.free(); set_smooth(m)
    o = bpy.data.objects.new(name, m)
    o.data.materials.append(mat)
    o.location = loc
    o.visible_shadow = False
    link_obj(o, col)
    if parent:
        o.parent = parent
    return o


def make_shadow_bypass_glass_mat(name, base_rgb=(0.015, 0.024, 0.065), emit_rgb=(0.12, 0.45, 0.85),
                                 emit_str=0.14, rough=0.12, alpha=0.42):
    """
    BLENDED translucent smoked architectural glass with LightPath Is Shadow Ray bypass
    so EEVEE/Cycles never wastes shadow ray passes through translucent glass!
    """
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = 'BLENDED'
    nt = mat.node_tree; nt.nodes.clear()
    out   = nt.nodes.new("ShaderNodeOutputMaterial")
    lp    = nt.nodes.new("ShaderNodeLightPath")
    trans = nt.nodes.new("ShaderNodeBsdfTransparent")
    bsdf  = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (*base_rgb, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.18
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Specular IOR Level"].default_value = 0.65
    bsdf.inputs["Coat Weight"].default_value = 0.85
    bsdf.inputs["Coat Roughness"].default_value = 0.06
    bsdf.inputs["Emission Color"].default_value = (*emit_rgb, 1.0)
    bsdf.inputs["Emission Strength"].default_value = emit_str

    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.30
    mr = nt.nodes.new("ShaderNodeMapRange"); mr.clamp = True
    mr.inputs["From Min"].default_value = 0.0; mr.inputs["From Max"].default_value = 1.0
    mr.inputs["To Min"].default_value = alpha * 0.72; mr.inputs["To Max"].default_value = min(0.92, alpha * 1.45)
    nt.links.new(lw.outputs["Fresnel"], mr.inputs["Value"])

    mx_vis = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(mr.outputs["Result"], mx_vis.inputs["Fac"])
    nt.links.new(trans.outputs["BSDF"], mx_vis.inputs[1])
    nt.links.new(bsdf.outputs["BSDF"], mx_vis.inputs[2])

    mx_sh = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(lp.outputs["Is Shadow Ray"], mx_sh.inputs["Fac"])
    nt.links.new(mx_vis.outputs["Shader"], mx_sh.inputs[1])
    nt.links.new(trans.outputs["BSDF"], mx_sh.inputs[2])
    nt.links.new(mx_sh.outputs["Shader"], out.inputs["Surface"])
    return mat


def make_light_beam_mat(name, col_rgb=(0.18, 0.78, 1.0), emit_str=1.35, max_alpha=0.22, edge_pow=3.2):
    """
    Pure Additive Fake-Volumetric Stage Beam / Cathedral Light Shaft Shader (BLENDED, ZERO plastic cones!):
    - Pure ShaderNodeAddShader(Transparent, Emission) -> real luminous concert haze (zero milky grey occlusion!).
    - Steep radial grazing softness via |dot(Normal, Incoming)|^edge_pow -> cone edges vanish into air!
    - Smooth UV V fade reaching 0.0 by v=0.90 (zero floor intersection cuts!).
    - Mandatory ShaderNodeLightPath (Is Shadow Ray -> Transparent BSDF) bypass.
    """
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = 'BLENDED'
    nt = mat.node_tree; nt.nodes.clear()
    out   = nt.nodes.new("ShaderNodeOutputMaterial")
    lp    = nt.nodes.new("ShaderNodeLightPath")
    trans = nt.nodes.new("ShaderNodeBsdfTransparent")
    em    = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = emit_str

    # Steep |N·V|^edge_pow radial softness: bright luminous core, 0.000 at silhouette edges!
    geom = nt.nodes.new("ShaderNodeNewGeometry")
    vdot = nt.nodes.new("ShaderNodeVectorMath"); vdot.operation = 'DOT_PRODUCT'
    nt.links.new(geom.outputs["Normal"],   vdot.inputs[0])
    nt.links.new(geom.outputs["Incoming"], vdot.inputs[1])
    vabs = nt.nodes.new("ShaderNodeMath"); vabs.operation = 'ABSOLUTE'; vabs.use_clamp = True
    nt.links.new(vdot.outputs["Value"], vabs.inputs[0])
    pow_f = nt.nodes.new("ShaderNodeMath"); pow_f.operation = 'POWER'; pow_f.use_clamp = True
    pow_f.inputs[1].default_value = edge_pow
    nt.links.new(vabs.outputs["Value"], pow_f.inputs[0])

    # Smooth longitudinal V fade (v=0 at emitter -> ramps smoothly -> dissolves to 0.0 by v=0.90!)
    tc  = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["UV"], sep.inputs["Vector"])
    rmp_v = nt.nodes.new("ShaderNodeValToRGB"); rmp_v.color_ramp.interpolation = 'EASE'
    rmp_v.color_ramp.elements[0].position = 0.00; rmp_v.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    e1 = rmp_v.color_ramp.elements.new(0.10);     e1.color = (1.0, 1.0, 1.0, 1.0)
    e2 = rmp_v.color_ramp.elements.new(0.48);     e2.color = (0.42, 0.42, 0.42, 1.0)
    rmp_v.color_ramp.elements[-1].position = 0.90; rmp_v.color_ramp.elements[-1].color = (0.0, 0.0, 0.0, 1.0)
    nt.links.new(sep.outputs["Y"], rmp_v.inputs["Fac"])

    al_val = nt.nodes.new("ShaderNodeValue"); al_val.outputs[0].default_value = max_alpha
    m1 = nt.nodes.new("ShaderNodeMath"); m1.operation = 'MULTIPLY'
    m2 = nt.nodes.new("ShaderNodeMath"); m2.operation = 'MULTIPLY'; m2.use_clamp = True
    nt.links.new(pow_f.outputs["Value"], m1.inputs[0])
    nt.links.new(rmp_v.outputs["Color"], m1.inputs[1])
    nt.links.new(m1.outputs["Value"], m2.inputs[0])
    nt.links.new(al_val.outputs[0], m2.inputs[1])

    col_node = nt.nodes.new("ShaderNodeRGB")
    col_node.outputs[0].default_value = (*col_rgb, 1.0)
    col_scl = nt.nodes.new("ShaderNodeVectorMath"); col_scl.operation = 'SCALE'
    nt.links.new(col_node.outputs[0], col_scl.inputs[0])
    nt.links.new(m2.outputs["Value"], col_scl.inputs["Scale"])
    nt.links.new(col_scl.outputs["Vector"], em.inputs["Color"])

    add_vis = nt.nodes.new("ShaderNodeAddShader")
    nt.links.new(trans.outputs["BSDF"], add_vis.inputs[0])
    nt.links.new(em.outputs["Emission"], add_vis.inputs[1])

    # Cycles T4 optimization: emit strictly on Camera + Glossy rays (bypass Shadow/Diffuse/Transmission -> 0 fireflies!)
    ray_ok = nt.nodes.new("ShaderNodeMath"); ray_ok.operation = 'MAXIMUM'
    nt.links.new(lp.outputs["Is Camera Ray"], ray_ok.inputs[0])
    nt.links.new(lp.outputs["Is Glossy Ray"], ray_ok.inputs[1])
    mx_sh = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(ray_ok.outputs["Value"], mx_sh.inputs["Fac"])
    nt.links.new(trans.outputs["BSDF"], mx_sh.inputs[1])
    nt.links.new(add_vis.outputs["Shader"], mx_sh.inputs[2])
    nt.links.new(mx_sh.outputs["Shader"], out.inputs["Surface"])
    return {"mat": mat, "em": em, "col_node": col_node, "al_val": al_val}


def _build_beam_cone_mesh(name, r_top, r_bot, length, segs=28):
    """
    Open tapered cone mesh pivoting at emitter origin (0,0,0) and extending along -Z to -length,
    with clean UV Y in [0..1] (0 at emitter, 1 at far end).
    """
    bm = bmesh.new()
    uv_l = bm.loops.layers.uv.new("UVMap")
    n_rings = 6
    rings = []
    for ir in range(n_rings + 1):
        v_f = ir / float(n_rings)
        rad = lerp(r_top, r_bot, v_f)
        pz  = -v_f * length
        row = []
        for iseg in range(segs):
            ang = math.tau * (iseg / float(segs))
            row.append(bm.verts.new((rad * math.cos(ang), rad * math.sin(ang), pz)))
        rings.append((v_f, row))
    for ir in range(n_rings):
        v0, r0 = rings[ir]
        v1, r1 = rings[ir + 1]
        for iseg in range(segs):
            jn = (iseg + 1) % segs
            u0 = iseg / float(segs); u1 = (iseg + 1) / float(segs)
            fc = bm.faces.new((r0[iseg], r0[jn], r1[jn], r1[iseg]))
            for lp, uv in zip(fc.loops, ((u0, v0), (u1, v0), (u1, v1), (u0, v1))):
                lp[uv_l].uv = uv
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    m = bpy.data.meshes.new(name); bm.to_mesh(m); bm.free(); set_smooth(m)
    return m


def build_chamfered_mv_screen(name, col, parent, w, h, depth, init_img_path,
                              emit_str=1.08, center_vignette=0.0, grid_strength=0.0,
                              curve_deg=0.0, rim_col=(0.14, 0.84, 1.00)):
    """
    True 3D Chamfered Dark Smoked-Glass Screen Panel (NO blurry white borders!):
    - Solid chamfered dark glass slab + slim dark metallic-glass bezel (thick >= 0.04m -> zero 720p aliasing).
    - Optional smooth curvature (curve_deg > 0 for curved arena Jumbotron).
    - Smooth dark edge vignette + optional calibrated dark center vignette behind 3D text!
    """
    root = bpy.data.objects.new(f"{name}_Root", None)
    link_obj(root, col)
    if parent:
        root.parent = parent

    mat_body = make_pbr_mat(
        f"{name}_BodyMat", (0.012, 0.015, 0.036, 1.0),
        metallic=0.68, roughness=0.22, coat=0.78, coat_rough=0.08, spec=0.55
    )
    mat_rim = make_pbr_mat(
        f"{name}_RimMat", (*rim_col, 1.0),
        metallic=0.20, roughness=0.18, coat=0.40,
        emission=(*rim_col, 1.0), emission_str=1.65
    )

    if abs(curve_deg) < 0.5:
        # Flat 3D chamfered-glass screen slab
        _make_beveled_box(f"{name}_Slab", (0.0, depth * 0.5 + 0.015, 0.0), (w + 0.14, depth, h + 0.14), mat_body, col, root, bev_w=0.025)
        # Thin architectural edge accent bars (top & bottom, >= 0.04m thick!)
        bm_r = bmesh.new()
        _add_box(bm_r, 0.0, 0.0,  h * 0.5 + 0.062, w + 0.14, 0.045, 0.042)
        _add_box(bm_r, 0.0, 0.0, -h * 0.5 - 0.062, w + 0.14, 0.045, 0.042)
        bmesh.ops.recalc_face_normals(bm_r, faces=bm_r.faces)
        mr = bpy.data.meshes.new(f"{name}_RimM"); bm_r.to_mesh(mr); bm_r.free()
        o_r = bpy.data.objects.new(f"{name}_Rim", mr); o_r.data.materials.append(mat_rim)
        o_r.visible_shadow = False
        link_obj(o_r, col); o_r.parent = root

        bm_q = bmesh.new(); uv_q = bm_q.loops.layers.uv.new("UVMap")
        vs = [
            bm_q.verts.new((-w * 0.5, 0.0, -h * 0.5)),
            bm_q.verts.new(( w * 0.5, 0.0, -h * 0.5)),
            bm_q.verts.new(( w * 0.5, 0.0,  h * 0.5)),
            bm_q.verts.new((-w * 0.5, 0.0,  h * 0.5)),
        ]
        fc = bm_q.faces.new(vs)
        for lp, uvc in zip(fc.loops, ((0, 0), (1, 0), (1, 1), (0, 1))):
            lp[uv_q].uv = uvc
        bmesh.ops.recalc_face_normals(bm_q, faces=bm_q.faces)
        mq = bpy.data.meshes.new(f"{name}_QuadM"); bm_q.to_mesh(mq); bm_q.free()
    else:
        # Smooth Curved Arena Giant LED Jumbotron + Dark Steel Backing Shell!
        ang_tot = math.radians(curve_deg)
        rad = w / ang_tot
        segs = 28
        bm_q = bmesh.new(); uv_q = bm_q.loops.layers.uv.new("UVMap")
        bm_b = bmesh.new()
        bm_r = bmesh.new()
        cols_q = []
        cols_b_f, cols_b_k = [], []
        for i in range(segs + 1):
            u = i / float(segs)
            a = (u - 0.5) * ang_tot
            px = rad * math.sin(a)
            py = -rad * (1.0 - math.cos(a))  # Concave curve gently embracing camera at -Y!
            vb = bm_q.verts.new((px, py, -h * 0.5))
            vt = bm_q.verts.new((px, py,  h * 0.5))
            cols_q.append((u, vb, vt))

            # Backing chassis slightly behind screen (+depth) and padded in height
            h_pad = h * 0.5 + 0.24
            cols_b_f.append((bm_b.verts.new((px, py + 0.05, -h_pad)), bm_b.verts.new((px, py + 0.05, h_pad))))
            cols_b_k.append((bm_b.verts.new((px, py + depth, -h_pad)), bm_b.verts.new((px, py + depth, h_pad))))

        for i in range(segs):
            u0, b0, t0 = cols_q[i]
            u1, b1, t1 = cols_q[i + 1]
            fc = bm_q.faces.new((b0, b1, t1, t0))
            for lp, uvc in zip(fc.loops, ((u0, 0.0), (u1, 0.0), (u1, 1.0), (u0, 1.0))):
                lp[uv_q].uv = uvc
            # Backing faces
            bf0, tf0 = cols_b_f[i]; bf1, tf1 = cols_b_f[i + 1]
            bk0, tk0 = cols_b_k[i]; bk1, tk1 = cols_b_k[i + 1]
            bm_b.faces.new((bf0, bf1, tf1, tf0))
            bm_b.faces.new((bk1, bk0, tk0, tk1))
            bm_b.faces.new((tf0, tf1, tk1, tk0))
            bm_b.faces.new((bf1, bf0, bk0, bk1))
            # Top & bottom glowing LED trim segments
            px_m = 0.5 * (cols_q[i][1].co.x + cols_q[i + 1][1].co.x)
            py_m = 0.5 * (cols_q[i][1].co.y + cols_q[i + 1][1].co.y)
            seg_w = (cols_q[i + 1][1].co - cols_q[i][1].co).length + 0.04
            rz_seg = math.atan2(cols_q[i + 1][1].co.y - cols_q[i][1].co.y, cols_q[i + 1][1].co.x - cols_q[i][1].co.x)
            _add_box(bm_r, px_m, py_m - 0.03,  h * 0.5 + 0.16, seg_w, 0.10, 0.10, rot_z=rz_seg)
            _add_box(bm_r, px_m, py_m - 0.03, -h * 0.5 - 0.16, seg_w, 0.10, 0.10, rot_z=rz_seg)

        bmesh.ops.recalc_face_normals(bm_q, faces=bm_q.faces)
        bmesh.ops.recalc_face_normals(bm_b, faces=bm_b.faces)
        bmesh.ops.recalc_face_normals(bm_r, faces=bm_r.faces)
        mq = bpy.data.meshes.new(f"{name}_QuadM"); bm_q.to_mesh(mq); bm_q.free(); set_smooth(mq)
        mb = bpy.data.meshes.new(f"{name}_BackM"); bm_b.to_mesh(mb); bm_b.free(); set_smooth(mb)
        mr = bpy.data.meshes.new(f"{name}_RimM");  bm_r.to_mesh(mr); bm_r.free()
        ob = bpy.data.objects.new(f"{name}_Back", mb); ob.data.materials.append(mat_body); ob.visible_shadow = False
        orim = bpy.data.objects.new(f"{name}_Rim", mr); orim.data.materials.append(mat_rim); orim.visible_shadow = False
        link_obj(ob, col); ob.parent = root
        link_obj(orim, col); orim.parent = root

    # Screen Shader: MV Image Texture + Smooth Edge Vignette + Optional Center Dark Scrim + Subtle LED Grid!
    mat_scr = bpy.data.materials.new(f"{name}_ScrMat")
    mat_scr.use_nodes = True
    nt = mat_scr.node_tree; nt.nodes.clear()
    out  = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.008, 0.010, 0.022, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.05
    bsdf.inputs["Roughness"].default_value = 0.08
    bsdf.inputs["Specular IOR Level"].default_value = 0.45
    bsdf.inputs["Coat Weight"].default_value = 0.65
    bsdf.inputs["Coat Roughness"].default_value = 0.05

    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.extension = 'EXTEND'
    if init_img_path and os.path.exists(init_img_path):
        im = bpy.data.images.load(init_img_path, check_existing=False)
        im.colorspace_settings.name = 'sRGB'
        tex.image = im

    tc  = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["UV"], sep.inputs["Vector"])

    # Soft dark edge vignette so screen edges integrate cleanly into chamfered dark glass frame
    dx = nt.nodes.new("ShaderNodeMath"); dx.operation = 'SUBTRACT'; dx.inputs[1].default_value = 0.50
    dy = nt.nodes.new("ShaderNodeMath"); dy.operation = 'SUBTRACT'; dy.inputs[1].default_value = 0.50
    sx = nt.nodes.new("ShaderNodeMath"); sx.operation = 'MULTIPLY'; sx.inputs[1].default_value = 1.95
    sy = nt.nodes.new("ShaderNodeMath"); sy.operation = 'MULTIPLY'; sy.inputs[1].default_value = 1.95
    px = nt.nodes.new("ShaderNodeMath"); px.operation = 'POWER';    px.inputs[1].default_value = 2.0
    py = nt.nodes.new("ShaderNodeMath"); py.operation = 'POWER';    py.inputs[1].default_value = 2.0
    d2 = nt.nodes.new("ShaderNodeMath"); d2.operation = 'ADD'
    nt.links.new(sep.outputs["X"], dx.inputs[0]); nt.links.new(dx.outputs["Value"], sx.inputs[0]); nt.links.new(sx.outputs["Value"], px.inputs[0])
    nt.links.new(sep.outputs["Y"], dy.inputs[0]); nt.links.new(dy.outputs["Value"], sy.inputs[0]); nt.links.new(sy.outputs["Value"], py.inputs[0])
    nt.links.new(px.outputs["Value"], d2.inputs[0]); nt.links.new(py.outputs["Value"], d2.inputs[1])

    edge_mr = nt.nodes.new("ShaderNodeMapRange"); edge_mr.clamp = True; edge_mr.interpolation_type = 'SMOOTHSTEP'
    edge_mr.inputs["From Min"].default_value = 0.42; edge_mr.inputs["From Max"].default_value = 1.38
    edge_mr.inputs["To Min"].default_value = 1.00;   edge_mr.inputs["To Max"].default_value = 0.24
    nt.links.new(d2.outputs["Value"], edge_mr.inputs["Value"])

    col_sock = tex.outputs["Color"]

    # Optional subtle LED Jumbotron pixel-matrix texture
    if grid_strength > 0.001:
        brk = nt.nodes.new("ShaderNodeTexBrick")
        brk.inputs["Scale"].default_value = 180.0
        brk.inputs["Mortar Size"].default_value = 0.08
        brk.inputs["Mortar Smooth"].default_value = 0.15
        brk.inputs["Color1"].default_value = (1.0, 1.0, 1.0, 1.0)
        brk.inputs["Color2"].default_value = (0.96, 0.96, 1.0, 1.0)
        brk.inputs["Mortar"].default_value = (0.18, 0.20, 0.26, 1.0)
        nt.links.new(tc.outputs["UV"], brk.inputs["Vector"])
        mx_g = nt.nodes.new("ShaderNodeMix"); mx_g.data_type = 'RGBA'; mx_g.blend_type = 'MULTIPLY'
        mx_g.inputs[0].default_value = grid_strength
        nt.links.new(col_sock, mx_g.inputs[6])
        nt.links.new(brk.outputs["Color"], mx_g.inputs[7])
        col_sock = mx_g.outputs[2]

    # Multiply by edge vignette
    mx_ev = nt.nodes.new("ShaderNodeMix"); mx_ev.data_type = 'RGBA'; mx_ev.blend_type = 'MULTIPLY'
    mx_ev.inputs[0].default_value = 1.0
    nt.links.new(col_sock, mx_ev.inputs[6])
    nt.links.new(edge_mr.outputs["Result"], mx_ev.inputs[7])
    col_sock = mx_ev.outputs[2]

    # Optional dynamic dark center scrim behind 3D text (Jumbotron S07 -> 100% text legibility!)
    vig_val = nt.nodes.new("ShaderNodeValue"); vig_val.outputs[0].default_value = center_vignette
    if center_vignette >= 0.0:
        ctr_mr = nt.nodes.new("ShaderNodeMapRange"); ctr_mr.clamp = True; ctr_mr.interpolation_type = 'SMOOTHSTEP'
        ctr_mr.inputs["From Min"].default_value = 0.00; ctr_mr.inputs["From Max"].default_value = 0.94
        ctr_mr.inputs["To Min"].default_value = 1.00;   ctr_mr.inputs["To Max"].default_value = 0.00
        nt.links.new(d2.outputs["Value"], ctr_mr.inputs["Value"])
        ctr_fac = nt.nodes.new("ShaderNodeMath"); ctr_fac.operation = 'MULTIPLY'; ctr_fac.use_clamp = True
        nt.links.new(ctr_mr.outputs["Result"], ctr_fac.inputs[0])
        nt.links.new(vig_val.outputs[0], ctr_fac.inputs[1])
        mx_cv = nt.nodes.new("ShaderNodeMix"); mx_cv.data_type = 'RGBA'; mx_cv.blend_type = 'MIX'
        mx_cv.inputs[7].default_value = (0.005, 0.006, 0.016, 1.0)
        nt.links.new(ctr_fac.outputs["Value"], mx_cv.inputs[0])
        nt.links.new(col_sock, mx_cv.inputs[6])
        col_sock = mx_cv.outputs[2]

    emit_val = nt.nodes.new("ShaderNodeValue"); emit_val.outputs[0].default_value = emit_str
    if abs(curve_deg) >= 0.5:
        # Pure matte physical LED Jumbotron emitter -> ZERO overhead area-light specular glare rectangle!
        led_em = nt.nodes.new("ShaderNodeEmission")
        nt.links.new(col_sock, led_em.inputs["Color"])
        nt.links.new(emit_val.outputs[0], led_em.inputs["Strength"])
        nt.links.new(led_em.outputs["Emission"], out.inputs["Surface"])
    else:
        nt.links.new(col_sock, bsdf.inputs["Emission Color"])
        nt.links.new(emit_val.outputs[0], bsdf.inputs["Emission Strength"])
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    o_q = bpy.data.objects.new(f"{name}_Screen", mq)
    o_q.data.materials.append(mat_scr)
    o_q.visible_shadow = False
    link_obj(o_q, col); o_q.parent = root

    return {"root": root, "tex": tex, "emit_val": emit_val, "vig_val": vig_val, "mat_rim": mat_rim}


# ===========================================================================
# SCENE S06 (67.50s - 78.70s): MONUMENTAL CLOCKWORK SANCTUARY (WORLD ORIGIN)
# ===========================================================================
def build_clockwork_sanctuary(col, cc0_dir, mv_clips_dir):
    root = bpy.data.objects.new("S06_ClockworkSanctuary_Root", None)
    link_obj(root, col)

    # 1. DARK OBSIDIAN MIRROR FLOOR (roughness 0.12-0.18 + EEVEE Reflection Plane probe!)
    mat_floor = bpy.data.materials.new("ClockObsidianFloorMat")
    mat_floor.use_nodes = True
    fnt = mat_floor.node_tree; fnt.nodes.clear()
    f_out  = fnt.nodes.new("ShaderNodeOutputMaterial")
    f_bsdf = fnt.nodes.new("ShaderNodeBsdfPrincipled")
    f_bsdf.inputs["Base Color"].default_value = (0.012, 0.017, 0.038, 1.0)
    f_bsdf.inputs["Metallic"].default_value = 0.24
    f_bsdf.inputs["Specular IOR Level"].default_value = 0.62
    f_bsdf.inputs["Coat Weight"].default_value = 0.82
    f_bsdf.inputs["Coat Roughness"].default_value = 0.07
    f_tc = fnt.nodes.new("ShaderNodeTexCoord")
    f_ns = fnt.nodes.new("ShaderNodeTexNoise")
    f_ns.inputs["Scale"].default_value = 3.2; f_ns.inputs["Detail"].default_value = 5.0; f_ns.inputs["Roughness"].default_value = 0.58
    f_mr = fnt.nodes.new("ShaderNodeMapRange"); f_mr.clamp = True
    f_mr.inputs["From Min"].default_value = 0.30; f_mr.inputs["From Max"].default_value = 0.72
    f_mr.inputs["To Min"].default_value = 0.11;   f_mr.inputs["To Max"].default_value = 0.19
    fnt.links.new(f_tc.outputs["Object"], f_ns.inputs["Vector"])
    fnt.links.new(f_ns.outputs["Fac"], f_mr.inputs["Value"])
    fnt.links.new(f_mr.outputs["Result"], f_bsdf.inputs["Roughness"])
    fnt.links.new(f_bsdf.outputs["BSDF"], f_out.inputs["Surface"])

    bm_fl = bmesh.new()
    bmesh.ops.create_grid(bm_fl, x_segments=1, y_segments=1, size=1.0,
                          matrix=Matrix.Translation((0.0, 64.0, 0.0)) @ Matrix.Diagonal((76.0, 148.0, 1.0, 1.0)))
    m_fl = bpy.data.meshes.new("ClockObsidianFloorM"); bm_fl.to_mesh(m_fl); bm_fl.free()
    o_fl = bpy.data.objects.new("ClockObsidianFloor", m_fl); o_fl.data.materials.append(mat_floor)
    link_obj(o_fl, col); o_fl.parent = root

    add_reflection_plane("ClockFloorReflPlane", col, (0.0, 58.0, 0.008), 58.0, 136.0, parent=root, influence_dist=6.0)

    # Soft horizon atmospheric mist veil at far end of 6-ring tunnel (Y = 126m -> dissolves horizon seamlessly!)
    mat_hveil = make_light_beam_mat("ClockHorizonMistMat", (0.06, 0.24, 0.62), emit_str=0.82, max_alpha=0.38, edge_pow=1.2)
    bm_hv = bmesh.new(); uv_hv = bm_hv.loops.layers.uv.new("UVMap")
    for lp, uv in zip(bm_hv.faces.new([
        bm_hv.verts.new((-68.0, 126.0, -1.0)),
        bm_hv.verts.new(( 68.0, 126.0, -1.0)),
        bm_hv.verts.new(( 68.0, 126.0, 32.0)),
        bm_hv.verts.new((-68.0, 126.0, 32.0)),
    ]).loops, ((0, 0.08), (1, 0.08), (1, 1.0), (0, 1.0))):
        lp[uv_hv].uv = uv
    m_hv = bpy.data.meshes.new("ClockHorizonMistM"); bm_hv.to_mesh(m_hv); bm_hv.free()
    o_hv = bpy.data.objects.new("ClockHorizonMist", m_hv); o_hv.data.materials.append(mat_hveil["mat"])
    o_hv.visible_shadow = False
    link_obj(o_hv, col); o_hv.parent = root

    # V5 True Camera-Ray Alpha-Blended Dark Sapphire Depth Haze Planes (MixShader -> physically attenuates far Rings 3-6 & ColStrips behind L15a!)
    def _make_dark_depth_haze_mat(h_name, col_rgb=(0.012, 0.022, 0.068), emit_str=0.14, max_alpha=0.56):
        mat_h = bpy.data.materials.new(h_name)
        mat_h.use_nodes = True
        if hasattr(mat_h, "surface_render_method"):
            mat_h.surface_render_method = 'BLENDED'
        hnt = mat_h.node_tree; hnt.nodes.clear()
        h_out = hnt.nodes.new("ShaderNodeOutputMaterial")
        h_lp  = hnt.nodes.new("ShaderNodeLightPath")
        h_tr  = hnt.nodes.new("ShaderNodeBsdfTransparent")
        h_em  = hnt.nodes.new("ShaderNodeEmission")
        h_em.inputs["Strength"].default_value = emit_str
        h_col = hnt.nodes.new("ShaderNodeRGB")
        h_col.outputs[0].default_value = (*col_rgb, 1.0)
        hnt.links.new(h_col.outputs[0], h_em.inputs["Color"])
        h_tc  = hnt.nodes.new("ShaderNodeTexCoord")
        h_sep = hnt.nodes.new("ShaderNodeSeparateXYZ")
        hnt.links.new(h_tc.outputs["UV"], h_sep.inputs["Vector"])
        # Soft vertical feather at top & bottom edges so zero horizontal edge seam ever shows!
        h_rmp = hnt.nodes.new("ShaderNodeValToRGB"); h_rmp.color_ramp.interpolation = 'EASE'
        h_rmp.color_ramp.elements[0].position = 0.00; h_rmp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
        he1 = h_rmp.color_ramp.elements.new(0.14);    he1.color = (1.0, 1.0, 1.0, 1.0)
        he2 = h_rmp.color_ramp.elements.new(0.84);    he2.color = (1.0, 1.0, 1.0, 1.0)
        h_rmp.color_ramp.elements[-1].position = 1.00; h_rmp.color_ramp.elements[-1].color = (0.0, 0.0, 0.0, 1.0)
        hnt.links.new(h_sep.outputs["Y"], h_rmp.inputs["Fac"])
        h_al = hnt.nodes.new("ShaderNodeValue"); h_al.outputs[0].default_value = max_alpha
        h_mul = hnt.nodes.new("ShaderNodeMath"); h_mul.operation = 'MULTIPLY'; h_mul.use_clamp = True
        hnt.links.new(h_rmp.outputs["Color"], h_mul.inputs[0])
        hnt.links.new(h_al.outputs[0], h_mul.inputs[1])
        h_mix = hnt.nodes.new("ShaderNodeMixShader")
        hnt.links.new(h_mul.outputs["Value"], h_mix.inputs["Fac"])
        hnt.links.new(h_tr.outputs["BSDF"], h_mix.inputs[1])
        hnt.links.new(h_em.outputs["Emission"], h_mix.inputs[2])
        h_cam = hnt.nodes.new("ShaderNodeMixShader")
        hnt.links.new(h_lp.outputs["Is Camera Ray"], h_cam.inputs["Fac"])
        hnt.links.new(h_tr.outputs["BSDF"], h_cam.inputs[1])
        hnt.links.new(h_mix.outputs["Shader"], h_cam.inputs[2])
        hnt.links.new(h_cam.outputs["Shader"], h_out.inputs["Surface"])
        return {"mat": mat_h, "em": h_em, "col_node": h_col, "al_val": h_al}

    mid_mists = []
    for mi, (my_m, base_al, fade_start_y, fade_span_y) in enumerate((
        (35.0, 0.56, 15.0, 7.5),   # Dedicated L15a deep-portal separator (dims Rings 3-6 & ColStrips behind 68.50s, fades before Ring 1!)
        (62.0, 0.46, 40.0, 11.0),  # Mid-tunnel atmospheric depth plane
        (94.0, 0.42, 72.0, 11.0),  # Deep-tunnel horizon separator
    )):
        mm_mat = _make_dark_depth_haze_mat(f"ClockMidMistMat_{mi}", (0.012, 0.022, 0.068), emit_str=0.14, max_alpha=base_al)
        bm_mm = bmesh.new(); uv_mm = bm_mm.loops.layers.uv.new("UVMap")
        for lp, uv in zip(bm_mm.faces.new([
            bm_mm.verts.new((-48.0, my_m, -1.0)),
            bm_mm.verts.new(( 48.0, my_m, -1.0)),
            bm_mm.verts.new(( 48.0, my_m, 26.0)),
            bm_mm.verts.new((-48.0, my_m, 26.0)),
        ]).loops, ((0, 0.0), (1, 0.0), (1, 1.0), (0, 1.0))):
            lp[uv_mm].uv = uv
        m_mm = bpy.data.meshes.new(f"ClockMidMistM_{mi}"); bm_mm.to_mesh(m_mm); bm_mm.free()
        o_mm = bpy.data.objects.new(f"ClockMidMist_{mi}", m_mm)
        o_mm.data.materials.append(mm_mat["mat"])
        o_mm.visible_shadow = False
        o_mm.visible_diffuse = False
        o_mm.visible_glossy = False
        link_obj(o_mm, col); o_mm.parent = root
        mid_mists.append({"obj": o_mm, "mat": mm_mat, "y": my_m, "base_al": base_al, "fade_y": fade_start_y, "fade_span": fade_span_y})

    # 2. SHARED TITANIUM, GOLD & DYNAMIC ACCENT MATERIALS (ZERO DITHERED!)
    mat_titanium = make_pbr_mat(
        "ClockBrushedTitanium", (0.032, 0.042, 0.068, 1.0),
        metallic=0.84, roughness=0.26, coat=0.45, coat_rough=0.14, spec=0.58
    )
    mat_obsidian_ped = make_pbr_mat(
        "ClockObsidianPedestal", (0.012, 0.016, 0.032, 1.0),
        metallic=0.36, roughness=0.16, coat=0.82, coat_rough=0.06, spec=0.62
    )
    mat_gold_trim = make_pbr_mat(
        "ClockAntiqueGold", (0.82, 0.62, 0.30, 1.0),
        metallic=0.90, roughness=0.22, coat=0.35,
        emission=(0.95, 0.72, 0.34, 1.0), emission_str=0.42
    )
    mat_inlay_primary = make_pbr_mat(
        "ClockInlayPrimary", (0.14, 0.84, 1.00, 1.0),
        metallic=0.0, roughness=0.18, coat=0.0,
        emission=(0.14, 0.84, 1.00, 1.0), emission_str=2.15
    )
    mat_inlay_accent = make_pbr_mat(
        "ClockInlayAccent", (1.00, 0.16, 0.56, 1.0),
        metallic=0.0, roughness=0.18, coat=0.0,
        emission=(1.00, 0.16, 0.56, 1.0), emission_str=1.95
    )
    mat_hand_min = make_pbr_mat(
        "ClockMinuteHandMat", (0.20, 0.70, 0.94, 1.0),
        metallic=0.62, roughness=0.22, coat=0.38,
        emission=(0.18, 0.80, 1.00, 1.0), emission_str=1.65
    )
    mat_hand_sec = make_pbr_mat(
        "ClockSecondHandMat", (1.00, 0.24, 0.44, 1.0),
        metallic=0.45, roughness=0.20, coat=0.38,
        emission=(1.00, 0.26, 0.48, 1.0), emission_str=1.85
    )
    mat_col_strip_near = make_pbr_mat(
        "ClockColStripNearMat", (1.00, 0.16, 0.56, 1.0),
        metallic=0.0, roughness=0.18, coat=0.0,
        emission=(1.00, 0.16, 0.56, 1.0), emission_str=1.95
    )
    mat_col_strip_far = make_pbr_mat(
        "ClockColStripFarMat", (1.00, 0.16, 0.56, 1.0),
        metallic=0.0, roughness=0.18, coat=0.0,
        emission=(1.00, 0.16, 0.56, 1.0), emission_str=1.95
    )
    mat_arc_glass = make_shadow_bypass_glass_mat(
        "ClockArcSmokedGlass", base_rgb=(0.014, 0.024, 0.072),
        emit_rgb=(0.16, 0.52, 0.92), emit_str=0.16, rough=0.14, alpha=0.46
    )

    # 3. FLOOR GLOWING INLAY RINGS & CATHEDRAL GUIDE LINES (thick >= 0.06m -> ZERO 720p moire!)
    bm_fin = bmesh.new()
    # Concentric floor inlay arcs around Pedestal (0, 13.5, 0)
    for rad_f, w_f in ((2.15, 0.065), (4.60, 0.060), (8.40, 0.070)):
        segs_f = 72
        for k in range(segs_f):
            a0 = math.tau * k / segs_f
            a1 = math.tau * (k + 1) / segs_f
            am = 0.5 * (a0 + a1)
            seg_len = 2.0 * rad_f * math.sin(math.pi / segs_f) + 0.015
            _add_box(bm_fin, rad_f * math.cos(am), 13.5 + rad_f * math.sin(am), 0.010, w_f, seg_len, 0.016, rot_z=am)
    # Two perspective nave floor rails leading from pedestal all the way down the 6-ring tunnel!
    for side in (-1.0, 1.0):
        _add_box(bm_fin, side * 5.2, 62.0, 0.010, 0.075, 110.0, 0.016)
    bmesh.ops.recalc_face_normals(bm_fin, faces=bm_fin.faces)
    m_fin = bpy.data.meshes.new("ClockFloorInlaysM"); bm_fin.to_mesh(m_fin); bm_fin.free()
    o_fin = bpy.data.objects.new("ClockFloorInlays", m_fin); o_fin.data.materials.append(mat_inlay_primary)
    o_fin.visible_shadow = False
    link_obj(o_fin, col); o_fin.parent = root

    # 4. HERO REFLECTIVE OBSIDIAN PEDESTAL + CC0 `mantel_clock_01` AT (0.0, 13.5, 0.0)
    ped_root = bpy.data.objects.new("HeroClockPedestal_Root", None)
    ped_root.location = (0.0, 13.5, 0.0)
    link_obj(ped_root, col); ped_root.parent = root

    bm_ped = bmesh.new()
    bmesh.ops.create_cone(bm_ped, cap_ends=True, cap_tris=False, segments=48, radius1=1.42, radius2=1.34, depth=0.18,
                          matrix=Matrix.Translation((0.0, 0.0, 0.09)))
    bmesh.ops.create_cone(bm_ped, cap_ends=True, cap_tris=False, segments=48, radius1=1.08, radius2=0.98, depth=1.22,
                          matrix=Matrix.Translation((0.0, 0.0, 0.79)))
    bmesh.ops.create_cone(bm_ped, cap_ends=True, cap_tris=False, segments=48, radius1=1.18, radius2=1.14, depth=0.16,
                          matrix=Matrix.Translation((0.0, 0.0, 1.48)))
    bmesh.ops.recalc_face_normals(bm_ped, faces=bm_ped.faces)
    m_ped = bpy.data.meshes.new("ObsidianPedestalM"); bm_ped.to_mesh(m_ped); bm_ped.free(); set_smooth(m_ped)
    o_ped = bpy.data.objects.new("ObsidianPedestal", m_ped); o_ped.data.materials.append(mat_obsidian_ped)
    link_obj(o_ped, col); o_ped.parent = ped_root

    # Pedestal gold & cyan trim bands (>= 0.04m tall)
    bm_pt = bmesh.new()
    bmesh.ops.create_cone(bm_pt, cap_ends=False, segments=48, radius1=1.195, radius2=1.195, depth=0.045,
                          matrix=Matrix.Translation((0.0, 0.0, 1.42)))
    bmesh.ops.create_cone(bm_pt, cap_ends=False, segments=48, radius1=1.435, radius2=1.435, depth=0.045,
                          matrix=Matrix.Translation((0.0, 0.0, 0.14)))
    m_pt = bpy.data.meshes.new("PedestalTrimM"); bm_pt.to_mesh(m_pt); bm_pt.free(); set_smooth(m_pt)
    o_pt = bpy.data.objects.new("PedestalTrim", m_pt); o_pt.data.materials.append(mat_gold_trim)
    o_pt.visible_shadow = False
    link_obj(o_pt, col); o_pt.parent = ped_root

    # CC0 mantel_clock_01 seated cleanly on pedestal top (Z = 1.56m, native 0.342x0.161m -> scale 4.4 => 1.50m wide x 0.71m tall!)
    mantel_dir = os.path.join(cc0_dir, "models", "mantel_clock_01")
    mantel_obj = import_cc0_model(
        "MantelClockHero", mantel_dir, col, parent=ped_root,
        location=(0.0, 0.0, 1.56), rotation=(0.0, 0.0, 0.0), scale=4.4,
        center_xy=True, ground_z=True
    )

    # Dedicated hero museum & architectural Cycles lighting (visible_camera=False; fill Area lights visible_glossy=False!)
    for l_nm, l_loc, l_rot, l_sx, l_sy, l_en, l_col, l_sh, l_vg in (
        ("ClockPedKey",    (-1.6, 10.6, 3.8), (math.radians(52), 0.0, math.radians(-28)),  1.6,  1.2,  175.0, (1.00, 0.84, 0.62), True,  True),
        ("ClockPedRimC",   ( 2.4, 15.2, 3.6), (math.radians(62), 0.0, math.radians(142)),  1.8,  1.4,  250.0, (0.16, 0.82, 1.00), False, False),
        ("ClockPedRimM",   (-2.6, 15.0, 3.2), (math.radians(66), 0.0, math.radians(-140)), 1.8,  1.4,  195.0, (1.00, 0.20, 0.58), False, False),
        ("ClockNaveKey",   ( 0.0, 19.0, 16.5),(math.radians(18), 0.0, 0.0),                9.0,  9.0, 2900.0, (0.48, 0.72, 1.00), False, False),
        ("ClockDeepWash",  ( 0.0, 44.0, 15.0),(math.radians(24), 0.0, 0.0),               12.0, 10.0, 4200.0, (0.52, 0.34, 0.96), False, False),
        ("ClockDeepWash2", ( 0.0, 74.0, 16.0),(math.radians(22), 0.0, 0.0),               14.0, 12.0, 4800.0, (0.86, 0.24, 0.58), False, False),
        ("ClockDeepWash3", ( 0.0, 98.0, 16.5),(math.radians(20), 0.0, 0.0),               14.0, 12.0, 3600.0, (0.98, 0.66, 0.32), False, False),
        ("ClockColRimL",   (-10.2, 30.0, 8.2),(math.radians(58), 0.0, math.radians(-78)),  8.0,  4.0, 1750.0, (0.20, 0.72, 1.00), False, False),
        ("ClockColRimR",   ( 10.2, 56.0, 8.2),(math.radians(58), 0.0, math.radians( 78)),  8.0,  4.0, 1950.0, (0.78, 0.28, 0.92), False, False),
        ("ClockColRimL2",  (-10.2, 78.0, 8.2),(math.radians(58), 0.0, math.radians(-78)),  8.0,  4.0, 2100.0, (1.00, 0.32, 0.54), False, False),
    ):
        ld = bpy.data.lights.new(l_nm, type='AREA')
        ld.shape = 'RECTANGLE'; ld.size = l_sx; ld.size_y = l_sy
        ld.energy = l_en; ld.color = l_col; ld.use_shadow = l_sh
        lo = bpy.data.objects.new(l_nm, ld)
        lo.location = l_loc; lo.rotation_euler = l_rot
        lo.visible_camera = False
        lo.visible_glossy = l_vg
        link_obj(lo, col); lo.parent = root

    # 5. SIX TELESCOPING GIANT 3D CLOCKWORK TUNNEL RINGS (PER-RING DISTANCE EMISSION FALLOFF!)
    def _make_ring_inlay_mat(r_idx, is_accent):
        col_init = (1.00, 0.16, 0.56, 1.0) if is_accent else (0.14, 0.84, 1.00, 1.0)
        str_init = 1.95 if is_accent else 2.15
        return make_pbr_mat(
            f"ClockRingInlayMat_{r_idx}", col_init,
            metallic=0.0, roughness=0.18, coat=0.0,
            emission=col_init, emission_str=str_init
        )

    def _build_giant_clock_ring(r_name, cx, cy, cz, r_in, r_out, depth, n_maj, n_min, inlay_mat, add_cogs=False):
        r_root = bpy.data.objects.new(f"{r_name}_Root", None)
        r_root.location = (cx, cy, cz)
        link_obj(r_root, col); r_root.parent = root

        # Main brushed titanium ring
        m_main = _add_ring_mesh(f"{r_name}_BodyM", r_in, r_out, depth, segs=96)
        o_main = bpy.data.objects.new(f"{r_name}_Body", m_main); o_main.data.materials.append(mat_titanium)
        o_main.visible_shadow = False
        link_obj(o_main, col); o_main.parent = r_root

        # Luminous inlay thin bevel ring (thick >= 0.065m!)
        r_mid = 0.5 * (r_in + r_out)
        in_w = max(0.065, (r_out - r_in) * 0.16)
        m_in = _add_ring_mesh(f"{r_name}_InlayM", r_mid - in_w * 0.5, r_mid + in_w * 0.5, depth + 0.03, segs=96)
        o_in = bpy.data.objects.new(f"{r_name}_Inlay", m_in); o_in.data.materials.append(inlay_mat)
        o_in.visible_shadow = False
        link_obj(o_in, col); o_in.parent = r_root

        # Bold anti-aliased hour/minute tick markers + optional outer cathedral cogs
        bm_tk = bmesh.new()
        bm_gd = bmesh.new()
        for k in range(n_maj):
            ang = math.tau * k / n_maj
            ca, sa = math.cos(ang), math.sin(ang)
            tk_len = (r_out - r_in) * 1.45
            tk_w   = max(0.11, r_in * 0.022)
            rr = r_in - tk_len * 0.35
            _add_box(bm_gd, rr * ca, -depth * 0.18, rr * sa, tk_len, depth * 0.45, tk_w, rot_y=-ang)
        for k in range(n_min):
            if n_maj > 0 and (k % max(1, n_min // n_maj) == 0):
                continue
            ang = math.tau * k / n_min
            ca, sa = math.cos(ang), math.sin(ang)
            tk_len = (r_out - r_in) * 0.65
            tk_w   = max(0.055, r_in * 0.0085)
            rr = r_in - tk_len * 0.25
            _add_box(bm_tk, rr * ca, -depth * 0.12, rr * sa, tk_len, depth * 0.32, tk_w, rot_y=-ang)
        if add_cogs:
            n_cogs = 24
            for k in range(n_cogs):
                ang = math.tau * k / n_cogs
                ca, sa = math.cos(ang), math.sin(ang)
                rr = r_out + 0.34
                _add_box(bm_tk, rr * ca, 0.0, rr * sa, 0.76, depth * 0.68, 0.38, rot_y=-ang)

        bmesh.ops.recalc_face_normals(bm_tk, faces=bm_tk.faces)
        bmesh.ops.recalc_face_normals(bm_gd, faces=bm_gd.faces)
        m_tk = bpy.data.meshes.new(f"{r_name}_TicksM"); bm_tk.to_mesh(m_tk); bm_tk.free()
        o_tk = bpy.data.objects.new(f"{r_name}_Ticks", m_tk); o_tk.data.materials.append(mat_titanium); o_tk.visible_shadow = False
        link_obj(o_tk, col); o_tk.parent = r_root

        m_gd = bpy.data.meshes.new(f"{r_name}_HoursM"); bm_gd.to_mesh(m_gd); bm_gd.free()
        o_gd = bpy.data.objects.new(f"{r_name}_Hours", m_gd); o_gd.data.materials.append(mat_gold_trim); o_gd.visible_shadow = False
        link_obj(o_gd, col); o_gd.parent = r_root
        return r_root

    # V4 6-Ring Telescoping Fly-Through Tunnel (Y = 24..102m): active rings frame outer edges with 0% text overlap,
    # distant rings (> 32m) automatically dim emission via distance falloff for crisp text contrast!
    ring_specs = [
        ("ClockRing1",  0.00,  24.0, 6.80,  8.40,  9.12, 0.46, 12, 48, False, False,  4.8),
        ("ClockRing2",  0.40,  39.0, 6.25, 10.20, 11.00, 0.54, 12, 48, True,  False, -3.6),
        ("ClockRing3", -0.35,  54.0, 6.00, 11.20, 12.05, 0.62, 12, 40, False, True,   2.8),
        ("ClockRing4",  0.35,  69.0, 6.00, 11.80, 12.70, 0.66, 12, 40, True,  True,  -3.2),
        ("ClockRing5",  0.00,  82.0, 6.00, 12.20, 13.20, 0.76, 12, 48, False, True,   4.2),  # Golden Portal Rush Ring!
        ("ClockRing6",  0.00, 102.0, 6.20, 13.80, 14.90, 0.84, 12, 36, True,  True,  -2.4),  # Deep Cathedral Horizon Ring!
    ]
    rings_list = []
    ring_inlays = []
    for ri, (r_nm, r_cx, r_cy, r_cz, r_in, r_out, r_dep, r_maj, r_min, is_acc, add_c, r_spd) in enumerate(ring_specs, start=1):
        r_mat = _make_ring_inlay_mat(ri, is_acc)
        r_obj = _build_giant_clock_ring(r_nm, r_cx, r_cy, r_cz, r_in, r_out, r_dep, r_maj, r_min, r_mat, add_cogs=add_c)
        rings_list.append({"obj": r_obj, "name": r_nm, "y": r_cy, "spd": r_spd, "idx": ri})
        ring_inlays.append({
            "mat": r_mat, "is_accent": is_acc, "y": r_cy,
            "base_s": 1.95 if is_acc else 2.15, "is_portal": (ri == 5),
        })
    ring1, ring2, ring3 = rings_list[0]["obj"], rings_list[1]["obj"], rings_list[2]["obj"]

    # 5B. MONUMENTAL 3D ANIMATED ESCAPEMENT CLOCK HANDS (raised to Z=7.60m so all 3 hands crown cleanly ABOVE L15a!)
    hands_root = bpy.data.objects.new("GiantClockHands_Root", None)
    hands_root.location = (0.0, 23.56, 7.60)
    link_obj(hands_root, col); hands_root.parent = root

    # Center mechanical hub boss
    bm_hub = bmesh.new()
    bmesh.ops.create_cone(bm_hub, cap_ends=True, segments=32, radius1=0.38, radius2=0.32, depth=0.36,
                          matrix=Matrix.Rotation(math.pi * 0.5, 4, 'X'))
    m_hub = bpy.data.meshes.new("ClockHubM"); bm_hub.to_mesh(m_hub); bm_hub.free(); set_smooth(m_hub)
    o_hub = bpy.data.objects.new("ClockHub", m_hub); o_hub.data.materials.append(mat_gold_trim); o_hub.visible_shadow = False
    link_obj(o_hub, col); o_hub.parent = hands_root

    def _make_hand(h_name, length, width, tail, thick, mat, y_off):
        bm_h = bmesh.new()
        _add_box(bm_h, 0.0, y_off, (length - tail) * 0.5, width, thick, length + tail)
        # Sleek diamond spear tip
        _add_box(bm_h, 0.0, y_off, length + 0.14, width * 1.45, thick * 1.05, 0.34, rot_y=math.radians(45.0))
        bmesh.ops.recalc_face_normals(bm_h, faces=bm_h.faces)
        mh = bpy.data.meshes.new(f"{h_name}M"); bm_h.to_mesh(mh); bm_h.free()
        oh = bpy.data.objects.new(h_name, mh); oh.data.materials.append(mat); oh.visible_shadow = False
        link_obj(oh, col); oh.parent = hands_root
        return oh

    hand_hr  = _make_hand("ClockHandHour",   3.20, 0.20, 0.55, 0.10, mat_gold_trim, 0.04)
    hand_min = _make_hand("ClockHandMinute", 4.60, 0.14, 0.70, 0.09, mat_hand_min, -0.06)
    hand_sec = _make_hand("ClockHandSecond", 5.40, 0.085,0.95, 0.075, mat_hand_sec, -0.16)

    # 5C. FLOATING TRANSLUCENT DARK SMOKED-GLASS PARALLAX FLANK ARCS (strictly side arcs along Y=31..76m -> 0% text hit!)
    parallax_arcs = []
    for ai, (ay, az, rin, rout, a0, a1, dep) in enumerate((
        (31.5, 5.50, 8.50, 9.35, math.radians(-28),  math.radians( 28), 0.18),  # Front-right flank parallax arc
        (46.5, 5.60, 8.80, 9.65, math.radians(152),  math.radians(208), 0.20),  # Mid-left flank parallax arc
        (61.5, 5.70, 9.20, 10.10, math.radians(-26), math.radians( 26), 0.22),  # Deep-right flank parallax arc
        (76.0, 5.80, 9.40, 10.30, math.radians(154), math.radians(206), 0.22),  # Portal-left flank parallax arc
    )):
        m_pa = _add_ring_mesh(f"ClockGlassArcM_{ai}", rin, rout, dep, segs=36, arc_start=a0, arc_end=a1)
        o_pa = bpy.data.objects.new(f"ClockGlassArc_{ai}", m_pa)
        o_pa.data.materials.append(mat_arc_glass)
        o_pa.location = (0.0, ay, az)
        o_pa.visible_shadow = False
        link_obj(o_pa, col); o_pa.parent = root
        parallax_arcs.append(o_pa)

    # 6. OBSIDIAN CATHEDRAL COLONNADE RIBS (8 bays @ |X|=10.85m; Near & Far strips split for clean distance emission falloff!)
    bm_col_b = bmesh.new()
    bm_col_e_near = bmesh.new()
    bm_col_e_far  = bmesh.new()
    for bi_c, py_c in enumerate((16.0, 28.0, 40.0, 52.0, 64.0, 76.0, 88.0, 100.0)):
        bm_et = bm_col_e_near if py_c <= 52.0 else bm_col_e_far
        for side in (-1.0, 1.0):
            _add_box(bm_col_b, side * 10.85, py_c, 7.8, 0.88, 1.55, 16.0)
            _add_box(bm_et,    side * 10.36, py_c - 0.74, 7.5, 0.085, 0.085, 14.8)
        if bi_c % 2 == 1:
            _add_box(bm_col_b, 0.0, py_c, 15.65, 22.0, 0.75, 0.65)
    bmesh.ops.recalc_face_normals(bm_col_b, faces=bm_col_b.faces)
    bmesh.ops.recalc_face_normals(bm_col_e_near, faces=bm_col_e_near.faces)
    bmesh.ops.recalc_face_normals(bm_col_e_far,  faces=bm_col_e_far.faces)
    m_cb = bpy.data.meshes.new("ClockColRibsM"); bm_col_b.to_mesh(m_cb); bm_col_b.free()
    o_cb = bpy.data.objects.new("ClockColRibs", m_cb); o_cb.data.materials.append(mat_titanium); o_cb.visible_shadow = False
    link_obj(o_cb, col); o_cb.parent = root
    m_ce = bpy.data.meshes.new("ClockColStripsM"); bm_col_e_near.to_mesh(m_ce); bm_col_e_near.free()
    o_ce = bpy.data.objects.new("ClockColStrips", m_ce); o_ce.data.materials.append(mat_col_strip_near); o_ce.visible_shadow = False
    link_obj(o_ce, col); o_ce.parent = root
    m_cef = bpy.data.meshes.new("ClockColStripsFarM"); bm_col_e_far.to_mesh(m_cef); bm_col_e_far.free()
    o_cef = bpy.data.objects.new("ClockColStripsFar", m_cef); o_cef.data.materials.append(mat_col_strip_far); o_cef.visible_shadow = False
    link_obj(o_cef, col); o_cef.parent = root

    # 6B. 12 WALL-MOUNTED COUNTER-ROTATING 3D CLOCKWORK SPUR GEARS (Y-Z plane @ |X|=10.25m -> huge parallax, 0% text hit!)
    def _build_spur_gear_mesh(g_name, r_in, r_out, thick, n_teeth=16, n_spokes=6):
        bm_g = bmesh.new()
        segs_g = n_teeth * 2
        half_x = thick * 0.5
        ring_v = []
        for i in range(segs_g):
            ang = math.tau * i / segs_g
            ca, sa = math.cos(ang), math.sin(ang)
            ring_v.append((
                bm_g.verts.new((-half_x, r_in * ca,  r_in * sa)),
                bm_g.verts.new((-half_x, r_out * ca, r_out * sa)),
                bm_g.verts.new(( half_x, r_out * ca, r_out * sa)),
                bm_g.verts.new(( half_x, r_in * ca,  r_in * sa)),
            ))
        for i in range(segs_g):
            a = ring_v[i]; b = ring_v[(i + 1) % segs_g]
            bm_g.faces.new((a[0], a[1], b[1], b[0]))
            bm_g.faces.new((a[1], a[2], b[2], b[1]))
            bm_g.faces.new((a[2], a[3], b[3], b[2]))
            bm_g.faces.new((a[3], a[0], b[0], b[3]))
        # Spur teeth around outer rim
        tooth_h = (r_out - r_in) * 0.82
        tooth_w = (math.tau * r_out / n_teeth) * 0.44
        for k in range(n_teeth):
            ang = math.tau * k / n_teeth
            rr = r_out + tooth_h * 0.45
            _add_box(bm_g, 0.0, rr * math.cos(ang), rr * math.sin(ang), thick * 0.85, tooth_h, tooth_w, rot_x=ang)
        # Spokes + central hub
        for k in range(n_spokes):
            ang = math.tau * k / n_spokes
            _add_box(bm_g, 0.0, (r_in * 0.52) * math.cos(ang), (r_in * 0.52) * math.sin(ang), thick * 0.65, r_in * 1.02, 0.16, rot_x=ang)
        bmesh.ops.create_cone(
            bm_g, cap_ends=True, segments=16, radius1=r_in * 0.24, radius2=r_in * 0.24, depth=thick * 1.35,
            matrix=Matrix.Rotation(math.pi * 0.5, 4, 'Y')
        )
        bmesh.ops.recalc_face_normals(bm_g, faces=bm_g.faces)
        mg = bpy.data.meshes.new(g_name); bm_g.to_mesh(mg); bm_g.free(); set_smooth(mg)
        return mg

    flank_gears = []
    gear_bays = [
        (30.0, 4.8, 2.35, 14.0),
        (43.0, 7.6, 2.65, -11.5),
        (56.5, 5.2, 2.80, 12.5),
        (68.5, 7.4, 2.95, -10.5),
        (80.5, 5.4, 3.05, 13.0),
        (93.5, 6.8, 3.25, -9.5),
    ]
    g_idx = 0
    for bay_i, (gy, gz, g_rad, g_spd) in enumerate(gear_bays):
        for side in (-1.0, 1.0):
            mg = _build_spur_gear_mesh(f"ClockFlankGearM_{g_idx}", g_rad * 0.72, g_rad, 0.28, n_teeth=16, n_spokes=6)
            og = bpy.data.objects.new(f"ClockFlankGear_{g_idx}", mg)
            og.data.materials.append(mat_gold_trim if ((bay_i + (0 if side < 0 else 1)) % 2 == 0) else mat_titanium)
            og.location = (side * 10.25, gy, gz if side < 0 else (12.4 - gz * 0.45))
            og.visible_shadow = False
            link_obj(og, col); og.parent = root
            flank_gears.append({"obj": og, "spd": g_spd * side, "phase": bay_i * 0.6})
            g_idx += 1

    # 6C. TWO MONUMENTAL SWINGING GOLD PENDULUMS (Y-Z plane @ X=+-9.75m, Y=76.5m -> 130 BPM swing, 0% corridor hit!)
    pendulums = []
    for side, p_nm in ((-1.0, "ClockPendulum_L"), (1.0, "ClockPendulum_R")):
        p_piv = bpy.data.objects.new(f"{p_nm}_Pivot", None)
        p_piv.location = (side * 9.75, 76.5, 15.20)
        link_obj(p_piv, col); p_piv.parent = root
        bm_pd = bmesh.new()
        _add_box(bm_pd, 0.0, 0.0, -4.75, 0.14, 0.18, 9.50)
        # Ornate beveled gold pendulum bob in Y-Z plane (strictly thin along X -> |X| >= 9.5m always!)
        bmesh.ops.create_cone(
            bm_pd, cap_ends=True, segments=32, radius1=1.18, radius2=1.18, depth=0.26,
            matrix=Matrix.Translation((0.0, 0.0, -9.65)) @ Matrix.Rotation(math.pi * 0.5, 4, 'Y')
        )
        bmesh.ops.recalc_face_normals(bm_pd, faces=bm_pd.faces)
        mpd = bpy.data.meshes.new(f"{p_nm}M"); bm_pd.to_mesh(mpd); bm_pd.free(); set_smooth(mpd)
        opd = bpy.data.objects.new(p_nm, mpd); opd.data.materials.append(mat_gold_trim)
        opd.visible_shadow = False
        link_obj(opd, col); opd.parent = p_piv
        pendulums.append({"pivot": p_piv, "mesh": opd, "side": side})

    # 7. FOUR ANGLED 3D CHAMFERED-GLASS MV SCREENS IN FLANK CORRIDORS (|X| >= 8.8m -> ZERO text overlap!)
    init_c1 = os.path.join(mv_clips_dir, "act3_1", "f_0001.jpg")
    init_c2 = os.path.join(mv_clips_dir, "act3_2", "f_0001.jpg")
    scr_L = build_chamfered_mv_screen("ClockMVScreen_L", col, root, 4.60, 2.5875, 0.14, init_c1, emit_str=0.98, rim_col=(0.14, 0.84, 1.00))
    scr_L["root"].location = (-8.80, 22.8, 4.30)
    scr_L["root"].rotation_euler = (0.0, 0.0, math.radians(28.0))

    scr_R = build_chamfered_mv_screen("ClockMVScreen_R", col, root, 4.60, 2.5875, 0.14, init_c2, emit_str=0.98, rim_col=(1.00, 0.18, 0.56))
    scr_R["root"].location = ( 8.85, 35.5, 4.70)
    scr_R["root"].rotation_euler = (0.0, 0.0, math.radians(-26.0))

    scr_DL = build_chamfered_mv_screen("ClockMVScreen_DL", col, root, 4.60, 2.5875, 0.15, init_c1, emit_str=0.90, rim_col=(0.86, 0.16, 0.48))
    scr_DL["root"].location = (-9.10, 67.5, 4.75)
    scr_DL["root"].rotation_euler = (0.0, 0.0, math.radians(25.0))

    scr_DR = build_chamfered_mv_screen("ClockMVScreen_DR", col, root, 4.60, 2.5875, 0.15, init_c2, emit_str=0.90, rim_col=(1.00, 0.68, 0.30))
    scr_DR["root"].location = (11.40, 76.5, 4.85)
    scr_DR["root"].rotation_euler = (0.0, 0.0, math.radians(-28.0))

    # 8. EIGHT PURE-ADDITIVE DIAGONAL LIGHT SHAFTS (Near & Far materials split so far shafts dim cleanly behind L15a @ 68.50s!)
    shaft_mat = make_light_beam_mat("ClockShaftBeamMat", (0.20, 0.72, 1.00), emit_str=1.35, max_alpha=0.22, edge_pow=3.0)
    shaft_mat_far = make_light_beam_mat("ClockShaftBeamFarMat", (0.20, 0.72, 1.00), emit_str=1.35, max_alpha=0.22, edge_pow=3.0)
    shaft_objs = []
    for si, (sx, sy, sz, rx, ry, r0, r1, ln) in enumerate((
        (-5.8, 13.5, 13.5,  8.0,  22.0, 0.40, 2.8, 14.5),
        ( 6.2, 14.2, 13.5,  6.0, -24.0, 0.40, 2.8, 14.5),
        (-7.5, 29.0, 16.0,  5.0,  20.0, 0.55, 3.6, 17.0),
        ( 7.5, 30.0, 16.0,  5.0, -20.0, 0.55, 3.6, 17.0),
        (-8.2, 54.0, 17.5,  4.0,  18.0, 0.65, 4.2, 18.5),
        ( 8.2, 55.0, 17.5,  4.0, -18.0, 0.65, 4.2, 18.5),
        (-8.6, 80.0, 17.8,  4.0,  18.0, 0.68, 4.4, 18.5),
        ( 8.6, 81.0, 17.8,  4.0, -18.0, 0.68, 4.4, 18.5),
    )):
        m_sh = _build_beam_cone_mesh(f"ClockShaftM_{si}", r0, r1, ln, segs=28)
        o_sh = bpy.data.objects.new(f"ClockShaft_{si}", m_sh)
        o_sh.data.materials.append(shaft_mat["mat"] if sy < 50.0 else shaft_mat_far["mat"])
        o_sh.location = (sx, sy, sz)
        o_sh.rotation_euler = (math.radians(rx), math.radians(ry), 0.0)
        o_sh.visible_shadow = False
        link_obj(o_sh, col); o_sh.parent = root
        shaft_objs.append(o_sh)

    # 9. 220 SMOOTH FLOATING SANCTUARY DUST MOTES (subdivisions=2 smooth spheres, excluding central lyric corridor!)
    rng = random.Random(406)
    mat_mote_c = make_pbr_mat("ClockMoteCyan", (0.48, 0.90, 1.00, 1.0), 0.0, 0.2, 0.0, emission=(0.48, 0.90, 1.00, 1.0), emission_str=1.95)
    mat_mote_g = make_pbr_mat("ClockMoteGold", (1.00, 0.80, 0.44, 1.0), 0.0, 0.2, 0.0, emission=(1.00, 0.76, 0.42, 1.0), emission_str=1.85)
    mote_groups = []
    for gi, mt_m in enumerate((mat_mote_c, mat_mote_g)):
        bm_m = bmesh.new()
        placed = 0
        while placed < 110:
            mx = rng.uniform(-11.0, 11.0)
            my = rng.uniform(7.0, 106.0)
            mz = rng.uniform(0.6, 12.2)
            # Keep central lyric reading corridor (|X| < 4.2m, Z in 2.4..7.0m) 100% free of distracting motes!
            if abs(mx) < 4.2 and 2.4 < mz < 7.0:
                continue
            sc = rng.uniform(0.015, 0.030)
            bmesh.ops.create_icosphere(bm_m, subdivisions=2, radius=sc, matrix=Matrix.Translation((mx, my, mz)))
            placed += 1
        mm = bpy.data.meshes.new(f"ClockDustMotesM_{gi}"); bm_m.to_mesh(mm); bm_m.free(); set_smooth(mm)
        om = bpy.data.objects.new(f"ClockDustMotes_{gi}", mm); om.data.materials.append(mt_m); om.visible_shadow = False
        om.visible_diffuse = False
        link_obj(om, col); om.parent = root
        mote_groups.append(om)

    return {
        "root": root,
        "ped_root": ped_root,
        "mantel_obj": mantel_obj,
        "ring1": ring1,
        "ring2": ring2,
        "ring3": ring3,
        "rings": rings_list,
        "ring_inlays": ring_inlays,
        "mid_mists": mid_mists,
        "flank_gears": flank_gears,
        "pendulums": pendulums,
        "hand_hr": hand_hr,
        "hand_min": hand_min,
        "hand_sec": hand_sec,
        "parallax_arcs": parallax_arcs,
        "scr_L": scr_L,
        "scr_R": scr_R,
        "scr_DL": scr_DL,
        "scr_DR": scr_DR,
        "shaft_mat": shaft_mat,
        "shaft_mat_far": shaft_mat_far,
        "hveil_mat": mat_hveil,
        "mat_inlay_primary": mat_inlay_primary,
        "mat_inlay_accent": mat_inlay_accent,
        "mat_hand_min": mat_hand_min,
        "mat_hand_sec": mat_hand_sec,
        "mat_col_strip_near": mat_col_strip_near,
        "mat_col_strip_far": mat_col_strip_far,
        "mote_groups": mote_groups,
    }


def _clock_effective_time(t):
    """
    V4 Fluid Time-Dilation Curve for S06 (ZERO Dead Freeze!):
    - t <= 77.50s: normal 1.0x time (t - 67.50)
    - 77.50s..78.38s: Slow-Breath deceleration down to 0.38x (cinematic breath, never freezes dead!)
    - 78.38s..78.68s: Golden Portal Surge accelerating smoothly back to 1.45x through Ring 5!
    """
    t0 = 67.50
    if t <= 77.50:
        return max(0.0, t - t0)
    base = 77.50 - t0
    if t <= 78.38:
        dur = 0.88
        u = clamp01((t - 77.50) / dur)
        # Integral of (1.0 - 0.62 * (3u^2 - 2u^3)) = u - 0.62 * (u^3 - 0.5*u^4)
        return base + dur * (u - 0.62 * (u ** 3 - 0.5 * (u ** 4)))
    base_sb = base + 0.88 * (1.0 - 0.62 * 0.5)
    dur_p = 0.30
    u_p = clamp01((t - 78.38) / dur_p)
    # Integral of (0.38 + 1.07 * u^2) = 0.38*u + (1.07/3)*u^3
    return base_sb + dur_p * (0.38 * u_p + (1.07 / 3.0) * (u_p ** 3))


def _escapement_step_angle(t_eff, tick_period=0.32, offset=0.14):
    """Crisp mechanical escapement tick-tock step (exact snap at 68.68s 'chiku' & 69.00s 'taku'!)."""
    phase = (t_eff - offset) / tick_period
    n = math.floor(phase)
    f = phase - n
    if f < 0.22:
        u = f / 0.22
        step = smootherstep(u) + 0.08 * math.sin(math.pi * u)
    else:
        step = 1.0
    return (n + step) * math.radians(6.0)


def animate_clockwork_sanctuary(clock_info, t, bass=0.0, cam_y=None):
    t_eff = _clock_effective_time(t)
    sec_ang = _escapement_step_angle(t_eff, tick_period=0.32, offset=0.18)
    tick_kick = 0.0
    for tk_t in (68.68, 69.00, 69.32):
        dt_k = t - tk_t
        if 0.0 <= dt_k < 0.18:
            tick_kick = max(tick_kick, math.exp(-dt_k * 20.0) * math.sin(dt_k * 42.0))

    # V5 Regal Wide-V Clock Hands strictly above L15a @ 68.26..69.54s (hub Z=7.60m -> v_min >= 0.76, zero glare clash!)
    clock_info["hand_sec"].rotation_euler = (0.0, -(math.radians(48.0) + sec_ang), 0.0)
    clock_info["hand_min"].rotation_euler = (0.0,  (math.radians(52.0) + t_eff * math.radians(3.5)), 0.0)
    clock_info["hand_hr"].rotation_euler  = (0.0, -(math.radians(64.0) + t_eff * math.radians(0.45)), 0.0)

    # Counter-rotating 6-ring telescoping cathedral tunnel + escapement recoil on Ring 1 & 2!
    for r_ent in clock_info["rings"]:
        recoil = 0.0
        if r_ent["idx"] == 1:
            recoil = math.radians(0.85 * tick_kick)
        elif r_ent["idx"] == 2:
            recoil = -math.radians(0.55 * tick_kick)
        r_ent["obj"].rotation_euler = (0.0, t_eff * math.radians(r_ent["spd"]) + recoil, 0.0)

    # 12 Wall-mounted counter-rotating 3D clockwork spur gears
    for g_ent in clock_info.get("flank_gears", []):
        g_ent["obj"].rotation_euler = (t_eff * math.radians(g_ent["spd"]) + g_ent["phase"], 0.0, 0.0)

    # 2 Monumental gold pendulums swinging in Y-Z plane at exact 130 BPM half-note rhythm!
    for p_ent in clock_info.get("pendulums", []):
        ang_p = p_ent["side"] * math.radians(13.5) * math.sin(t_eff * (math.pi / 0.4615))
        p_ent["pivot"].rotation_euler = (ang_p, 0.0, 0.0)

    # Translucent parallax flank clock arcs gently oscillate along corridor
    for ai, oa in enumerate(clock_info["parallax_arcs"]):
        sgn = 1.0 if ai % 2 == 0 else -1.0
        oa.rotation_euler = (0.0, sgn * t_eff * math.radians(2.8 + ai * 0.7), 0.0)

    # Dust motes drift continuously through Slow-Breath -> Golden Portal Rush!
    for gi, om in enumerate(clock_info["mote_groups"]):
        om.location = (
            0.22 * math.sin(t_eff * (0.45 + 0.18 * gi)),
            0.16 * math.cos(t_eff * (0.38 + 0.14 * gi)),
            0.35 * math.sin(t_eff * (0.52 + 0.15 * gi) + gi * 1.4),
        )

    # Smooth Chronological Color Shift across S06:
    # 67.50..71.36 (L15): Midnight Sapphire + Electric Cyan + Gold
    # 71.36..74.70 (L16): Cool Sapphire-Cyan + Soft Lavender
    # 74.70..78.38 (L17): High-Contrast Deep Crimson-Magenta tension
    # 78.38..78.68 (Portal Rush): Ring 5 ignites to champagne-gold into Arena drop!
    u_lav = smootherstep((t - 71.15) / 0.75) * (1.0 - smootherstep((t - 74.55) / 0.65))
    u_crm = smootherstep((t - 74.55) / 0.75)
    u_gld = smootherstep((t - 78.36) / 0.24)

    p_r = lerp(lerp(0.14, 0.42, u_lav), 1.00, u_crm)
    p_g = lerp(lerp(0.84, 0.72, u_lav), 0.14, u_crm)
    p_b = lerp(lerp(1.00, 1.00, u_lav), 0.46, u_crm)

    a_r = lerp(lerp(1.00, 0.56, u_lav), 1.00, u_crm)
    a_g = lerp(lerp(0.18, 0.44, u_lav), 0.08, u_crm)
    a_b = lerp(lerp(0.56, 1.00, u_lav), 0.34, u_crm)

    bass_mul = 1.0 + 0.16 * clamp01(bass) * (1.0 - 0.55 * smootherstep((t - 77.80) / 0.45))
    for mat_in, rgb, base_s in (
        (clock_info["mat_inlay_primary"], (p_r, p_g, p_b), 2.15),
        (clock_info["mat_inlay_accent"],  (a_r, a_g, a_b), 1.95),
    ):
        bs = mat_in.node_tree.nodes.get("Principled BSDF")
        if bs:
            bs.inputs["Emission Color"].default_value = (*rgb, 1.0)
            bs.inputs["Emission Strength"].default_value = base_s * bass_mul

    # Smoothly dim ClockHandMinute & ClockHandSecond during L15a read window (68.18..69.62s) -> crisp sculptural silhouette, ZERO white-hot glare!
    u_l15_dim = smootherstep((t - 68.08) / 0.18) * (1.0 - smootherstep((t - 69.54) / 0.24))
    bs_hm = clock_info["mat_hand_min"].node_tree.nodes.get("Principled BSDF")
    if bs_hm:
        bs_hm.inputs["Emission Color"].default_value = (p_r, p_g, p_b, 1.0)
        bs_hm.inputs["Emission Strength"].default_value = lerp(1.55, 0.65, u_l15_dim) * bass_mul
    bs_hs = clock_info["mat_hand_sec"].node_tree.nodes.get("Principled BSDF")
    if bs_hs:
        bs_hs.inputs["Emission Strength"].default_value = lerp(1.75, 0.80, u_l15_dim) * bass_mul

    # Distance-attenuated Colonnade Neon Strips (Near Y<=52 vs Far Y>=64 -> Far strips dim to 0.14x at 68.50s behind L15a!)
    cy_v = 0.0 if cam_y is None else float(cam_y)
    near_col_mul = lerp(0.68, 1.00, smootherstep((cy_v - 12.0) / 8.0))
    far_col_dist = max(0.0, 70.0 - cy_v)
    far_col_mul  = lerp(1.00, 0.14, smootherstep((far_col_dist - 24.0) / 16.0))
    for mat_cs, cmul in ((clock_info["mat_col_strip_near"], near_col_mul), (clock_info["mat_col_strip_far"], far_col_mul)):
        bs_cs = mat_cs.node_tree.nodes.get("Principled BSDF")
        if bs_cs:
            bs_cs.inputs["Emission Color"].default_value = (a_r, a_g, a_b, 1.0)
            bs_cs.inputs["Emission Strength"].default_value = 1.95 * bass_mul * cmul

    # Per-ring distance emission falloff (dist <= 28m -> 1.00x, dist >= 42m -> 0.10x -> crisp dark portal behind L15a!)
    for r_in in clock_info.get("ring_inlays", []):
        bs = r_in["mat"].node_tree.nodes.get("Principled BSDF")
        if not bs:
            continue
        rgb = (a_r, a_g, a_b) if r_in["is_accent"] else (p_r, p_g, p_b)
        portal_boost = 1.0
        if r_in["is_portal"] and u_gld > 0.001:
            rgb = (lerp(rgb[0], 1.00, u_gld), lerp(rgb[1], 0.80, u_gld), lerp(rgb[2], 0.36, u_gld))
            portal_boost = 1.0 + 0.45 * u_gld
        dist_mul = 1.0
        if cam_y is not None:
            d_ring = max(0.0, r_in["y"] - float(cam_y))
            dist_mul = lerp(1.00, 0.10, smootherstep((d_ring - 28.0) / 14.0))
        bs.inputs["Emission Color"].default_value = (*rgb, 1.0)
        bs.inputs["Emission Strength"].default_value = r_in["base_s"] * bass_mul * dist_mul * portal_boost

    # Smoothly fade true alpha-blended mid-tunnel dark depth haze planes before camera reaches them (ZERO sheet pop!)
    for mm in clock_info.get("mid_mists", []):
        mm["mat"]["col_node"].outputs[0].default_value = (
            lerp(0.012, 0.045, u_crm), lerp(0.022, 0.010, u_crm), lerp(0.068, 0.036, u_crm), 1.0
        )
        fade_near = 1.0 if cam_y is None else (1.0 - smootherstep((float(cam_y) - mm["fade_y"]) / mm["fade_span"]))
        mm["mat"]["al_val"].outputs[0].default_value = mm["base_al"] * fade_near
        hide_mm = (fade_near < 0.02)
        mm["obj"].hide_render = hide_mm
        mm["obj"].hide_viewport = hide_mm

    clock_info["shaft_mat"]["col_node"].outputs[0].default_value = (
        lerp(0.20, 0.96, u_crm), lerp(0.70, 0.16, u_crm), lerp(1.00, 0.48, u_crm), 1.0
    )
    clock_info["shaft_mat"]["em"].inputs["Strength"].default_value = lerp(1.30, 1.55, u_crm) * bass_mul
    far_sh_mul = lerp(0.20, 1.00, smootherstep((cy_v - 18.0) / 12.0))
    clock_info["shaft_mat_far"]["col_node"].outputs[0].default_value = (
        lerp(0.20, 0.96, u_crm), lerp(0.70, 0.16, u_crm), lerp(1.00, 0.48, u_crm), 1.0
    )
    clock_info["shaft_mat_far"]["em"].inputs["Strength"].default_value = lerp(1.30, 1.55, u_crm) * bass_mul * far_sh_mul
    clock_info["hveil_mat"]["col_node"].outputs[0].default_value = (
        lerp(0.06, 0.42, u_crm), lerp(0.22, 0.05, u_crm), lerp(0.58, 0.22, u_crm), 1.0
    )


# ===========================================================================
# SCENE S07 (78.70s - 88.00s): GRAND NIGHT CONCERT ARENA (OFFSET Y = +300m)
# ===========================================================================
ARENA_Y_OFFSET = 300.0


def build_live_concert_arena(col, mv_clips_dir):
    root = bpy.data.objects.new("S07_LiveArena_Root", None)
    root.location = (0.0, ARENA_Y_OFFSET, 0.0)
    link_obj(root, col)

    # 1. CURVED DARK OBSIDIAN REFLECTIVE CONCERT STAGE DECK + REFLECTION PLANE PROBE!
    mat_stage = bpy.data.materials.new("ArenaStageDeckMat")
    mat_stage.use_nodes = True
    snt = mat_stage.node_tree; snt.nodes.clear()
    s_out  = snt.nodes.new("ShaderNodeOutputMaterial")
    s_bsdf = snt.nodes.new("ShaderNodeBsdfPrincipled")
    s_bsdf.inputs["Base Color"].default_value = (0.008, 0.009, 0.018, 1.0)
    s_bsdf.inputs["Metallic"].default_value = 0.26
    s_bsdf.inputs["Specular IOR Level"].default_value = 0.68
    s_bsdf.inputs["Coat Weight"].default_value = 0.88
    s_bsdf.inputs["Coat Roughness"].default_value = 0.05
    s_tc = snt.nodes.new("ShaderNodeTexCoord")
    s_ns = snt.nodes.new("ShaderNodeTexNoise")
    s_ns.inputs["Scale"].default_value = 4.0; s_ns.inputs["Detail"].default_value = 4.0
    s_mr = snt.nodes.new("ShaderNodeMapRange"); s_mr.clamp = True
    s_mr.inputs["From Min"].default_value = 0.30; s_mr.inputs["From Max"].default_value = 0.72
    s_mr.inputs["To Min"].default_value = 0.10;   s_mr.inputs["To Max"].default_value = 0.16
    snt.links.new(s_tc.outputs["Object"], s_ns.inputs["Vector"])
    snt.links.new(s_ns.outputs["Fac"], s_mr.inputs["Value"])
    snt.links.new(s_mr.outputs["Result"], s_bsdf.inputs["Roughness"])
    snt.links.new(s_bsdf.outputs["BSDF"], s_out.inputs["Surface"])

    mat_truss = make_pbr_mat("ArenaSteelTruss", (0.018, 0.022, 0.036, 1.0), metallic=0.80, roughness=0.34, coat=0.25)
    mat_stage_gold = make_pbr_mat(
        "ArenaStageEdgeGold", (1.00, 0.80, 0.42, 1.0), 0.0, 0.16, 0.0,
        emission=(1.00, 0.78, 0.40, 1.0), emission_str=2.35
    )
    mat_stage_mag = make_pbr_mat(
        "ArenaStageEdgeMag", (1.00, 0.16, 0.56, 1.0), 0.0, 0.16, 0.0,
        emission=(1.00, 0.16, 0.56, 1.0), emission_str=2.25
    )
    mat_arena_ground = make_pbr_mat("ArenaBowlFloor", (0.004, 0.005, 0.012, 1.0), metallic=0.10, roughness=0.55)

    # Dark vast arena ground bowl beneath stage (-2.2m) so no void shows below crowd
    bm_ag = bmesh.new()
    bmesh.ops.create_grid(bm_ag, x_segments=1, y_segments=1, size=1.0,
                          matrix=Matrix.Translation((0.0, -6.0, -2.2)) @ Matrix.Diagonal((120.0, 110.0, 1.0, 1.0)))
    m_ag = bpy.data.meshes.new("ArenaBowlFloorM"); bm_ag.to_mesh(m_ag); bm_ag.free()
    o_ag = bpy.data.objects.new("ArenaBowlFloor", m_ag); o_ag.data.materials.append(mat_arena_ground)
    link_obj(o_ag, col); o_ag.parent = root

    # Main Curved Glossy Stage Deck (Z=0.0, curved semi-elliptical front thrust edge!)
    bm_st = bmesh.new()
    bm_se = bmesh.new()
    n_arc = 44
    top_ring, bot_ring = [], []
    # Back corners (-22, 16), (+22, 16) + sweeping front arc curving out to Y = -7.8m!
    pts_stage = [(-22.0, 16.5), (22.0, 16.5)]
    for i in range(n_arc + 1):
        a = lerp(0.0, math.pi, i / float(n_arc))
        px = 22.0 * math.cos(a)
        py = 5.5 - 13.0 * math.sin(a)  # sweeps smoothly from (22, 5.5) -> (0, -7.5) -> (-22, 5.5)
        pts_stage.append((px, py))
    for px, py in pts_stage:
        top_ring.append(bm_st.verts.new((px, py, 0.0)))
        bot_ring.append(bm_st.verts.new((px, py, -1.55)))
    bm_st.faces.new(top_ring[::-1])
    for i in range(len(pts_stage)):
        jn = (i + 1) % len(pts_stage)
        bm_st.faces.new((top_ring[i], top_ring[jn], bot_ring[jn], bot_ring[i]))
    # Glowing thick champagne-gold trim hugging curved front thrust edge (>= 0.095m thick!)
    for i in range(2, len(pts_stage) - 1):
        p0, p1 = pts_stage[i], pts_stage[i + 1]
        mx, my = 0.5 * (p0[0] + p1[0]), 0.5 * (p0[1] + p1[1])
        seg_l = math.hypot(p1[0] - p0[0], p1[1] - p0[1]) + 0.04
        ang = math.atan2(p1[1] - p0[1], p1[0] - p0[0])
        _add_box(bm_se, mx, my, -0.04, seg_l, 0.11, 0.095, rot_z=ang)
    # Recessed stage runway strips converging slightly toward center hero spot
    for sx in (-6.5, 6.5):
        _add_box(bm_se, sx, 3.5, 0.008, 0.085, 19.5, 0.016)
    bmesh.ops.recalc_face_normals(bm_st, faces=bm_st.faces)
    bmesh.ops.recalc_face_normals(bm_se, faces=bm_se.faces)
    m_st = bpy.data.meshes.new("ArenaStageDeckM"); bm_st.to_mesh(m_st); bm_st.free()
    o_st = bpy.data.objects.new("ArenaStageDeck", m_st); o_st.data.materials.append(mat_stage)
    link_obj(o_st, col); o_st.parent = root

    m_se = bpy.data.meshes.new("ArenaStageEdgeM"); bm_se.to_mesh(m_se); bm_se.free()
    o_se = bpy.data.objects.new("ArenaStageEdge", m_se); o_se.data.materials.append(mat_stage_gold); o_se.visible_shadow = False
    link_obj(o_se, col); o_se.parent = root

    # 1B. Low-Profile Curved Stage-Front Floor Uplight Bars (Z=0.0..0.34m -> rich foreground parallax, 0% text/Jumbo hit!)
    bm_up_b = bmesh.new()
    bm_up_l = bmesh.new()
    for ui in range(18):
        ua = lerp(math.radians(18.0), math.radians(162.0), ui / 17.0)
        ux = 20.8 * math.cos(ua)
        uy = 5.5 - 12.1 * math.sin(ua)
        t_ang = math.atan2(-12.1 * math.cos(ua), -20.8 * math.sin(ua))
        _add_box(bm_up_b, ux, uy, 0.14, 0.72, 0.34, 0.28, rot_z=t_ang)
        _add_box(bm_up_l, ux, uy, 0.30, 0.62, 0.14, 0.06, rot_z=t_ang)
    bmesh.ops.recalc_face_normals(bm_up_b, faces=bm_up_b.faces)
    bmesh.ops.recalc_face_normals(bm_up_l, faces=bm_up_l.faces)
    m_upb = bpy.data.meshes.new("ArenaStageUplightsBodyM"); bm_up_b.to_mesh(m_upb); bm_up_b.free()
    o_upb = bpy.data.objects.new("ArenaStageUplightsBody", m_upb); o_upb.data.materials.append(mat_truss)
    o_upb.visible_shadow = False; link_obj(o_upb, col); o_upb.parent = root
    m_upl = bpy.data.meshes.new("ArenaStageUplightsLensM"); bm_up_l.to_mesh(m_upl); bm_up_l.free()
    o_upl = bpy.data.objects.new("ArenaStageUplightsLens", m_upl); o_upl.data.materials.append(mat_stage_gold)
    o_upl.visible_shadow = False; o_upl.visible_diffuse = False
    link_obj(o_upl, col); o_upl.parent = root

    # EEVEE Real-time Reflection Plane probe right above glossy stage deck!
    add_reflection_plane("ArenaStageReflPlane", col, (0.0, 4.0, 0.008), 44.0, 26.0, parent=root, influence_dist=5.5)

    # 2. EXACT 16:9 CURVED GIANT LED JUMBOTRON (20.2667x11.40m = 0.00% stretch!) + 2 CONCERT SIDE-WING LED PANELS!
    init_c3 = os.path.join(mv_clips_dir, "act3_3", "f_0001.jpg")
    jumbo_w = 11.40 * (16.0 / 9.0)  # 20.2667m -> exact 1.7778:1 matching act3_3 (960x540)!
    jumbo_h = 11.40
    jumbo_curve = 18.0
    jumbotron = build_chamfered_mv_screen(
        "ArenaJumbotronLED", col, root, w=jumbo_w, h=jumbo_h, depth=0.65,
        init_img_path=init_c3, emit_str=0.96, center_vignette=0.60,
        grid_strength=0.10, curve_deg=jumbo_curve, rim_col=(1.00, 0.78, 0.40)
    )
    jumbotron["root"].location = (0.0, 14.8, 7.30)

    # 2B. Flanking Curved Concert Side-Wing LED Equalizer Panels seamlessly continuing curvature to +-14.1m!
    mat_wing = bpy.data.materials.new("ArenaJumboWingMat")
    mat_wing.use_nodes = True
    wnt_w = mat_wing.node_tree; wnt_w.nodes.clear()
    ww_out = wnt_w.nodes.new("ShaderNodeOutputMaterial")
    ww_tc  = wnt_w.nodes.new("ShaderNodeTexCoord")
    ww_sep = wnt_w.nodes.new("ShaderNodeSeparateXYZ")
    wnt_w.links.new(ww_tc.outputs["UV"], ww_sep.inputs["Vector"])
    # Horizontal LED louver stripes + vertical gold/magenta/cyan concert gradient
    ww_wv = wnt_w.nodes.new("ShaderNodeTexWave")
    ww_wv.wave_type = 'BANDS'; ww_wv.bands_direction = 'Y'
    ww_wv.inputs["Scale"].default_value = 18.0; ww_wv.inputs["Detail"].default_value = 0.0
    wnt_w.links.new(ww_tc.outputs["UV"], ww_wv.inputs["Vector"])
    ww_rmp = wnt_w.nodes.new("ShaderNodeValToRGB"); ww_rmp.color_ramp.interpolation = 'EASE'
    ww_rmp.color_ramp.elements[0].position = 0.05; ww_rmp.color_ramp.elements[0].color = (0.08, 0.32, 0.65, 1.0)
    wwe1 = ww_rmp.color_ramp.elements.new(0.50);   wwe1.color = (0.92, 0.22, 0.54, 1.0)
    ww_rmp.color_ramp.elements[-1].position = 0.95; ww_rmp.color_ramp.elements[-1].color = (1.00, 0.74, 0.34, 1.0)
    wnt_w.links.new(ww_sep.outputs["Y"], ww_rmp.inputs["Fac"])
    ww_bar = wnt_w.nodes.new("ShaderNodeMapRange"); ww_bar.clamp = True
    ww_bar.inputs["From Min"].default_value = 0.25; ww_bar.inputs["From Max"].default_value = 0.85
    ww_bar.inputs["To Min"].default_value = 0.14;   ww_bar.inputs["To Max"].default_value = 1.00
    wnt_w.links.new(ww_wv.outputs["Fac"], ww_bar.inputs["Value"])
    ww_mul = wnt_w.nodes.new("ShaderNodeMix"); ww_mul.data_type = 'RGBA'; ww_mul.blend_type = 'MULTIPLY'
    ww_mul.inputs[0].default_value = 1.0
    wnt_w.links.new(ww_rmp.outputs["Color"], ww_mul.inputs[6])
    wnt_w.links.new(ww_bar.outputs["Result"], ww_mul.inputs[7])
    wing_emit_v = wnt_w.nodes.new("ShaderNodeValue"); wing_emit_v.outputs[0].default_value = 0.78
    ww_em = wnt_w.nodes.new("ShaderNodeEmission")
    wnt_w.links.new(ww_mul.outputs[2], ww_em.inputs["Color"])
    wnt_w.links.new(wing_emit_v.outputs[0], ww_em.inputs["Strength"])
    wnt_w.links.new(ww_em.outputs["Emission"], ww_out.inputs["Surface"])

    ang_j = math.radians(jumbo_curve)
    rad_j = jumbo_w / ang_j
    wing_arc = math.radians(3.45)  # ~3.88m curved wing per side -> spans seamlessly from 16:9 screen to truss towers!
    wing_gap = math.radians(0.18)
    for w_side, w_nm in ((-1.0, "ArenaJumboWing_L"), (1.0, "ArenaJumboWing_R")):
        bm_wg = bmesh.new(); uv_wg = bm_wg.loops.layers.uv.new("UVMap")
        bm_wb = bmesh.new()
        w_segs = 8
        a_start = w_side * (ang_j * 0.5 + wing_gap)
        a_end   = w_side * (ang_j * 0.5 + wing_gap + wing_arc)
        if a_start > a_end:
            a_start, a_end = a_end, a_start
        w_cols = []
        w_bf, w_bk = [], []
        for wi in range(w_segs + 1):
            uw = wi / float(w_segs)
            aa = lerp(a_start, a_end, uw)
            px = rad_j * math.sin(aa)
            py = -rad_j * (1.0 - math.cos(aa))
            w_cols.append((uw, bm_wg.verts.new((px, py, -jumbo_h * 0.5)), bm_wg.verts.new((px, py, jumbo_h * 0.5))))
            hp = jumbo_h * 0.5 + 0.24
            w_bf.append((bm_wb.verts.new((px, py + 0.05, -hp)), bm_wb.verts.new((px, py + 0.05, hp))))
            w_bk.append((bm_wb.verts.new((px, py + 0.65, -hp)), bm_wb.verts.new((px, py + 0.65, hp))))
        for wi in range(w_segs):
            u0, b0, t0 = w_cols[wi]; u1, b1, t1 = w_cols[wi + 1]
            fc = bm_wg.faces.new((b0, b1, t1, t0))
            for lp_w, uv_w in zip(fc.loops, ((u0, 0.0), (u1, 0.0), (u1, 1.0), (u0, 1.0))):
                lp_w[uv_wg].uv = uv_w
            bf0, tf0 = w_bf[wi]; bf1, tf1 = w_bf[wi + 1]
            bk0, tk0 = w_bk[wi]; bk1, tk1 = w_bk[wi + 1]
            bm_wb.faces.new((bf0, bf1, tf1, tf0)); bm_wb.faces.new((bk1, bk0, tk0, tk1))
            bm_wb.faces.new((tf0, tf1, tk1, tk0)); bm_wb.faces.new((bf1, bf0, bk0, bk1))
        bmesh.ops.recalc_face_normals(bm_wg, faces=bm_wg.faces)
        bmesh.ops.recalc_face_normals(bm_wb, faces=bm_wb.faces)
        mwg = bpy.data.meshes.new(w_nm + "M"); bm_wg.to_mesh(mwg); bm_wg.free(); set_smooth(mwg)
        owg = bpy.data.objects.new(w_nm, mwg); owg.data.materials.append(mat_wing)
        owg.visible_shadow = False; owg.visible_diffuse = False
        link_obj(owg, col); owg.parent = jumbotron["root"]
        mwb = bpy.data.meshes.new(w_nm + "_BackM"); bm_wb.to_mesh(mwb); bm_wb.free(); set_smooth(mwb)
        owb = bpy.data.objects.new(w_nm + "_Back", mwb); owb.data.materials.append(mat_truss)
        owb.visible_shadow = False
        link_obj(owb, col); owb.parent = jumbotron["root"]

    # 3. THICK ANTI-ALIASED ARENA TRUSS RIGS & SPEAKER LINE ARRAYS (minimum member >= 0.14m -> ZERO 720p moire!)
    bm_tr = bmesh.new()
    # Main vertical truss towers flanking Jumbotron (X = +/-15.2m & +/-20.8m)
    for tx in (-15.2, 15.2, -20.8, 20.8):
        _add_box(bm_tr, tx, 12.6, 8.2, 0.55, 0.55, 16.8)
        _add_box(bm_tr, tx, 13.8, 8.2, 0.42, 0.42, 16.8)
        for tz in (2.0, 5.2, 8.4, 11.6, 14.8):
            _add_box(bm_tr, tx, 13.2, tz, 0.52, 1.35, 0.18)
    # Overhead grand concert lighting bridge truss spanning X = -22..+22m at Z = 15.2m, Y = 11.4m
    _add_box(bm_tr, 0.0, 11.0, 15.4, 44.0, 0.28, 0.28)
    _add_box(bm_tr, 0.0, 12.6, 15.4, 44.0, 0.28, 0.28)
    _add_box(bm_tr, 0.0, 11.8, 14.3, 44.0, 0.24, 0.24)
    for gx in range(-20, 21, 4):
        _add_box(bm_tr, float(gx), 11.8, 14.9, 0.18, 1.65, 1.15)
    # Hanging line-array concert speaker clusters (X = +/-16.8m, Z = 10.6m)
    for side in (-1.0, 1.0):
        for sk in range(7):
            _add_box(bm_tr, side * 16.8, 11.2 - sk * 0.06, 12.2 - sk * 0.52, 1.25, 0.88, 0.42, rot_x=math.radians(sk * 3.5))
    bmesh.ops.recalc_face_normals(bm_tr, faces=bm_tr.faces)
    m_tr = bpy.data.meshes.new("ArenaTrussRigM"); bm_tr.to_mesh(m_tr); bm_tr.free()
    o_tr = bpy.data.objects.new("ArenaTrussRig", m_tr); o_tr.data.materials.append(mat_truss); o_tr.visible_shadow = False
    link_obj(o_tr, col); o_tr.parent = root

    # Flanking rose-magenta vertical truss accent strips
    bm_tm = bmesh.new()
    for tx in (-14.7, 14.7):
        _add_box(bm_tm, tx, 12.2, 7.6, 0.11, 0.11, 13.8)
    m_tm = bpy.data.meshes.new("ArenaTrussNeonM"); bm_tm.to_mesh(m_tm); bm_tm.free()
    o_tm = bpy.data.objects.new("ArenaTrussNeon", m_tm); o_tm.data.materials.append(mat_stage_mag); o_tm.visible_shadow = False
    link_obj(o_tm, col); o_tm.parent = root

    # 4. 14 PURE-ADDITIVE SWEEPING STAGE LIGHT BEAMS (Mirrored L/R Colors & Phases, ZERO floor/Jumbotron piercing!)
    bm_gold = make_light_beam_mat("ArenaBeamGold",    (1.00, 0.78, 0.36), emit_str=1.65, max_alpha=0.28, edge_pow=3.2)
    bm_mag  = make_light_beam_mat("ArenaBeamMagenta", (1.00, 0.16, 0.56), emit_str=1.60, max_alpha=0.26, edge_pow=3.2)
    bm_cyn  = make_light_beam_mat("ArenaBeamCyan",    (0.14, 0.86, 1.00), emit_str=1.55, max_alpha=0.25, edge_pow=3.2)

    stage_beams = []
    # 8 Overhead truss spotlights: L/R mirrored colors & phases, shortened to 14.2m fading to 0.0 BEFORE reaching Z=0!
    ov_xs   = (-14.5, -10.5, -6.5, -2.5, 2.5, 6.5, 10.5, 14.5)
    ov_mats = (bm_cyn, bm_mag, bm_gold, bm_mag, bm_mag, bm_gold, bm_mag, bm_cyn)
    for bi, (bx, b_mt) in enumerate(zip(ov_xs, ov_mats)):
        m_b = _build_beam_cone_mesh(f"ArenaBeamOvM_{bi}", 0.15, 2.65, 14.2, segs=28)
        o_b = bpy.data.objects.new(f"ArenaBeamOv_{bi}", m_b)
        o_b.data.materials.append(b_mt["mat"])
        o_b.location = (bx, 10.4, 14.2)
        o_b.visible_shadow = False
        link_obj(o_b, col); o_b.parent = root
        base_yaw = -bx * 1.55  # symmetric outward fan!
        stage_beams.append({
            "obj": o_b, "kind": "overhead", "x": bx, "sgn": -1.0 if bx < 0 else 1.0,
            "base_rx": -26.0, "base_ry": base_yaw, "phase": abs(bx) * 0.18, "idx": bi,
        })

    # 6 Skyward concert fan beams STRICTLY BEHIND Jumbotron (Y=+17.8m, shooting UP & OUTWARD -> ZERO Jumbotron piercing!)
    fl_xs   = (-13.0, -8.2, -3.6, 3.6, 8.2, 13.0)
    fl_mats = (bm_cyn, bm_mag, bm_gold, bm_gold, bm_mag, bm_cyn)
    for fi, (fx, b_mt) in enumerate(zip(fl_xs, fl_mats)):
        m_b = _build_beam_cone_mesh(f"ArenaBeamFlM_{fi}", 0.24, 5.4, 44.0, segs=28)
        o_b = bpy.data.objects.new(f"ArenaBeamFl_{fi}", m_b)
        o_b.data.materials.append(b_mt["mat"])
        o_b.location = (fx, 17.8, 2.4)
        o_b.visible_shadow = False
        link_obj(o_b, col); o_b.parent = root
        stage_beams.append({
            "obj": o_b, "kind": "floor", "x": fx, "sgn": -1.0 if fx < 0 else 1.0,
            "base_rx": 172.0, "base_ry": -fx * 2.15, "phase": abs(fx) * 0.20 + 0.9, "idx": fi,
        })

    # 5. 2,300 INSTANCED LOW-POLY EMISSIVE CROWD PENLIGHTS (Dense Pit + Wings, ZERO Point Lights -> ~2.4 MB RAM!)
    rng_p = random.Random(407)
    mat_pen_w = make_pbr_mat("PenlightWarmWhite", (1.00, 0.92, 0.78, 1.0), 0.0, 0.2, 0.0, emission=(1.00, 0.90, 0.72, 1.0), emission_str=2.85)
    mat_pen_m = make_pbr_mat("PenlightMagenta",   (1.00, 0.18, 0.58, 1.0), 0.0, 0.2, 0.0, emission=(1.00, 0.18, 0.58, 1.0), emission_str=3.05)
    mat_pen_c = make_pbr_mat("PenlightCyan",      (0.16, 0.88, 1.00, 1.0), 0.0, 0.2, 0.0, emission=(0.16, 0.88, 1.00, 1.0), emission_str=2.90)
    pen_mats = [mat_pen_w, mat_pen_m, mat_pen_c]
    pen_bms  = [bmesh.new(), bmesh.new(), bmesh.new()]

    def _add_penlight(bm_target, x, y, z, tilt_x, tilt_y, sc=1.0):
        mat_p = (
            Matrix.Translation((x, y, z))
            @ Matrix.Rotation(tilt_y, 4, 'Y')
            @ Matrix.Rotation(tilt_x, 4, 'X')
        )
        bmesh.ops.create_cone(
            bm_target, cap_ends=True, segments=6,
            radius1=0.052 * sc, radius2=0.066 * sc, depth=0.46 * sc,
            matrix=mat_p
        )

    # 5A. Dense Arena Floor Standing Pit (1,350 raised penlights right in front of curved stage Y = -34..-7.8m!)
    placed_pit = 0
    while placed_pit < 1350:
        px = rng_p.uniform(-29.0, 29.0)
        py = rng_p.uniform(-34.5, -7.8)
        # Keep clear of curved front stage apron (y_edge = 5.5 - 13.0*sqrt(1 - (x/22)^2))
        if abs(px) < 22.6:
            y_stage_edge = 5.5 - 13.0 * math.sqrt(max(0.0, 1.0 - (px / 22.8) ** 2))
            if py > y_stage_edge - 0.65:
                continue
        pz = (-0.42 if py > -16.5 else -0.80) + rng_p.uniform(-0.20, 0.42) + max(0.0, (-py - 16.0) * 0.08)
        grp = rng_p.choices((0, 1, 2), weights=(0.35, 0.37, 0.28))[0]
        _add_penlight(pen_bms[grp], px, py, pz, rng_p.uniform(-0.26, 0.26), rng_p.uniform(-0.24, 0.24), sc=rng_p.uniform(0.95, 1.32))
        placed_pit += 1

    # 5A-FG. 36 Raised Foreground Pit Penlights hugging curved front stage apron (Z <= 0.92m -> lush jib parallax, 0% text hit!)
    for fi_p in range(36):
        fx_p = lerp(-11.4, 11.4, fi_p / 35.0) + rng_p.uniform(-0.18, 0.18)
        y_edge_f = 5.5 - 13.0 * math.sqrt(max(0.0, 1.0 - (fx_p / 22.8) ** 2))
        fy_p = y_edge_f - rng_p.uniform(1.15, 4.40)
        fz_p = rng_p.uniform(0.05, 0.62)  # Top stays strictly <= 0.92m!
        grp_f = fi_p % 3
        _add_penlight(pen_bms[grp_f], fx_p, fy_p, fz_p, rng_p.uniform(-0.22, 0.22), rng_p.uniform(-0.20, 0.20), sc=rng_p.uniform(1.05, 1.24))

    # 5B. Curved Stadium Amphitheater Wings & Rear Seating Tiers (950 penlights rising smoothly up to Z=+10.5m!)
    for _ in range(950):
        tier = rng_p.uniform(0.0, 1.0)
        rad_s = lerp(24.5, 48.0, tier)
        ang = rng_p.uniform(math.radians(150), math.radians(390))
        px = rad_s * 1.10 * math.cos(ang)
        py = 5.5 + rad_s * 0.90 * math.sin(ang)
        if py > 12.0 and abs(px) < 22.5:
            continue
        pz = lerp(0.25, 10.5, tier ** 1.12) + rng_p.uniform(-0.20, 0.28)
        grp = rng_p.choices((0, 1, 2), weights=(0.34, 0.36, 0.30))[0]
        _add_penlight(pen_bms[grp], px, py, pz, rng_p.uniform(-0.22, 0.22), rng_p.uniform(-0.22, 0.22), sc=rng_p.uniform(1.08, 1.48))

    penlight_groups = []
    for gi in range(3):
        bm_p = pen_bms[gi]
        bmesh.ops.recalc_face_normals(bm_p, faces=bm_p.faces)
        mp = bpy.data.meshes.new(f"ArenaPenlightsM_{gi}"); bm_p.to_mesh(mp); bm_p.free()
        op = bpy.data.objects.new(f"ArenaPenlights_{gi}", mp)
        op.data.materials.append(pen_mats[gi])
        op.visible_shadow = False
        op.visible_diffuse = False  # Cycles T4 fast: glossy stage reflection ON, 0 MIS diffuse fireflies!
        link_obj(op, col); op.parent = root
        penlight_groups.append(op)

    # 6. 180 SMOOTH INSTANCED GOLDEN / ROSE BOKEH LIGHT-MOTES (strictly excluding central lyric & face corridors!)
    mat_conf_g = make_pbr_mat("ArenaBokehGold", (1.00, 0.84, 0.46, 1.0), 0.0, 0.2, 0.0, emission=(1.00, 0.84, 0.46, 1.0), emission_str=2.2)
    mat_conf_m = make_pbr_mat("ArenaBokehRose", (1.00, 0.44, 0.72, 1.0), 0.0, 0.2, 0.0, emission=(1.00, 0.38, 0.68, 1.0), emission_str=2.1)
    confetti_groups = []
    for ci, mt_c in enumerate((mat_conf_g, mat_conf_m)):
        bm_cf = bmesh.new()
        placed_cf = 0
        while placed_cf < 90:
            cx = rng_p.uniform(-19.5, 19.5)
            cy = rng_p.uniform(-24.0, 10.0)
            cz = rng_p.uniform(0.8, 13.8)
            # Keep central lyric & Jumbotron portrait corridor + near-camera foreground 100% free of distracting rogue dots!
            if abs(cx) < 5.6 and -12.0 < cy < 11.5 and 0.8 < cz < 7.8:
                continue
            if -16.0 < cy < -7.5 and abs(cx) < 7.5 and cz < 5.5:
                continue
            sc = rng_p.uniform(0.018, 0.034)
            bmesh.ops.create_icosphere(bm_cf, subdivisions=2, radius=sc, matrix=Matrix.Translation((cx, cy, cz)))
            placed_cf += 1
        mcf = bpy.data.meshes.new(f"ArenaConfettiM_{ci}"); bm_cf.to_mesh(mcf); bm_cf.free(); set_smooth(mcf)
        ocf = bpy.data.objects.new(f"ArenaConfetti_{ci}", mcf); ocf.data.materials.append(mt_c)
        ocf.visible_shadow = False
        ocf.visible_diffuse = False
        link_obj(ocf, col); ocf.parent = root
        confetti_groups.append(ocf)

    # 6B. 60 DISTANT TWILIGHT STAR-MOTES FOR SERENE END TITLE SKY (visible strictly t >= 84.60s, ZERO shadow/diffuse!)
    mat_skym = make_pbr_mat("ArenaSkyMotesMat", (0.82, 0.88, 1.00, 1.0), 0.0, 0.2, 0.0, emission=(0.82, 0.88, 1.00, 1.0), emission_str=1.65)
    bm_sm = bmesh.new()
    for _ in range(60):
        sx = rng_p.uniform(-34.0, 34.0)
        sy = rng_p.uniform(-10.0, 26.0)
        sz = rng_p.uniform(19.5, 44.0)
        if abs(sx) < 5.5 and -26.0 < sy < -16.0 and 16.0 < sz < 22.0:
            continue
        bmesh.ops.create_icosphere(bm_sm, subdivisions=1, radius=rng_p.uniform(0.032, 0.070), matrix=Matrix.Translation((sx, sy, sz)))
    msm = bpy.data.meshes.new("ArenaSkyMotesM"); bm_sm.to_mesh(msm); bm_sm.free(); set_smooth(msm)
    osm = bpy.data.objects.new("ArenaSkyMotes", msm); osm.data.materials.append(mat_skym)
    osm.visible_shadow = False; osm.visible_diffuse = False
    osm.hide_render = True; osm.hide_viewport = True
    link_obj(osm, col); osm.parent = root

    # 7. ARENA STAGE LIGHTING (Cycles-safe: visible_camera=False, visible_glossy=False -> ZERO sky softboxes!)
    rim_lights = {}
    for l_nm, l_loc, l_rot, l_sx, l_sy, l_en, l_col in (
        ("ArenaWarmKey",   (  0.0, -3.5, 13.5), (math.radians(12), 0.0, 0.0),               14.0, 6.0, 1550.0, (1.00, 0.84, 0.60)),
        ("ArenaRimMagL",   (-16.0,  5.0,  9.5), (math.radians(42), 0.0, math.radians(-58)), 10.0, 6.0, 1650.0, (1.00, 0.36, 0.68)),
        ("ArenaRimCyanR",  ( 16.0,  5.0,  9.5), (math.radians(42), 0.0, math.radians( 58)), 10.0, 6.0, 1150.0, (0.42, 0.72, 1.00)),
    ):
        ld = bpy.data.lights.new(l_nm, type='AREA')
        ld.shape = 'RECTANGLE'; ld.size = l_sx; ld.size_y = l_sy
        ld.energy = l_en; ld.color = l_col; ld.use_shadow = False
        lo = bpy.data.objects.new(l_nm, ld)
        lo.location = l_loc; lo.rotation_euler = l_rot
        lo.visible_camera = False
        lo.visible_glossy = False
        link_obj(lo, col); lo.parent = root
        rim_lights[l_nm] = ld

    return {
        "root": root,
        "jumbotron": jumbotron,
        "wing_emit_val": wing_emit_v,
        "stage_beams": stage_beams,
        "beam_mats": [bm_gold, bm_mag, bm_cyn],
        "penlight_groups": penlight_groups,
        "confetti_groups": confetti_groups,
        "sky_motes": osm,
        "rim_lights": rim_lights,
    }


def animate_live_concert_arena(arena_info, t, bass=0.0):
    dt = max(0.0, t - 78.65)
    bass_m = 1.0 + 0.16 * clamp01(bass)

    # Dramatic beam opening sweep 78.68..80.10, DEAD-SYMMETRIC cathedral fan on 82.05 ('waratta'), FULL FADE TO 0 by 85.40s!
    u_open = smootherstep((t - 78.68) / 1.35)
    u_sym  = smootherstep((t - 81.25) / 0.50) * (1.0 - smootherstep((t - 82.66) / 0.70))
    u_out  = smootherstep((t - 84.35) / 1.05)  # Reaches 1.0 at 85.40s -> 0% beams on End Title Frame 52!

    for sb in arena_info["stage_beams"]:
        o = sb["obj"]
        ph = sb["phase"]
        sgn = sb["sgn"]
        if sb["kind"] == "overhead":
            # Dead-symmetric at 82.05s (sway=0.0 when u_sym=1.0!), lively mirrored sweep otherwise!
            sway_y = (1.0 - u_sym) * sgn * 10.0 * math.sin(dt * 1.15 + ph)
            sway_x = (1.0 - u_sym) * 6.0 * math.cos(dt * 0.85 + ph)
            rx = lerp(-12.0, sb["base_rx"], u_open) + sway_x - u_out * 14.0
            ry = sb["base_ry"] * lerp(0.55, 1.00, u_open) + sway_y
            o.rotation_euler = (math.radians(rx), math.radians(ry), 0.0)
        else:
            # Skyward fan beams strictly BEHIND Jumbotron (Y=+17.8m), soaring symmetrically into night sky!
            sway_y = (1.0 - u_sym) * sgn * 8.0 * math.sin(dt * 1.05 + ph)
            rx = lerp(168.0, sb["base_rx"], u_open) + u_out * 6.0
            ry = sb["base_ry"] * lerp(0.65, 1.08, u_open) + sway_y
            o.rotation_euler = (math.radians(rx), math.radians(ry), 0.0)

    # Pure additive beam intensity: electric at 79.00s, crisp on 80.60/82.05/84.10, ZERO on End Title 86.10s!
    u_drop_flare = smootherstep((t - 78.68) / 0.14) * (1.0 - smootherstep((t - 79.05) / 0.65))
    beam_str_mul = (1.0 + 0.30 * u_drop_flare) * bass_m * (1.0 - u_out)
    beam_al_mul  = (1.0 - u_out)
    for bi, bmt in enumerate(arena_info["beam_mats"]):
        base_s = (1.65, 1.60, 1.55)[bi]
        base_a = (0.28, 0.26, 0.25)[bi]
        bmt["em"].inputs["Strength"].default_value = base_s * beam_str_mul
        bmt["al_val"].outputs[0].default_value = base_a * beam_al_mul

    # Matte LED Jumbotron: vivid (0.94) on drop & pullback, subtle center vignette (0.72, emit 0.70) behind L18a/L18b!
    u_txt = smootherstep((t - 79.30) / 0.25) * (1.0 - smootherstep((t - 82.95) / 0.40))
    arena_info["jumbotron"]["vig_val"].outputs[0].default_value = lerp(0.24, 0.72, u_txt)
    arena_info["jumbotron"]["emit_val"].outputs[0].default_value = lerp(0.94, 0.70, u_txt) * lerp(1.0, 0.25, u_out) * (0.94 + 0.08 * clamp01(bass))
    if arena_info.get("wing_emit_val") is not None:
        arena_info["wing_emit_val"].outputs[0].default_value = lerp(0.86, 0.62, u_txt) * lerp(1.0, 0.18, u_out) * (0.92 + 0.14 * clamp01(bass))

    # Mirror L/R rim lights identically to warm champagne-gold during symmetric 'waratta' centerpiece (u_sym -> 1.0 @ 82.05s)!
    rl = arena_info.get("rim_lights", {})
    if "ArenaRimMagL" in rl and "ArenaRimCyanR" in rl:
        rl["ArenaRimMagL"].color   = (lerp(1.00, 1.00, u_sym), lerp(0.36, 0.72, u_sym), lerp(0.68, 0.44, u_sym))
        rl["ArenaRimMagL"].energy  = lerp(1550.0, 1350.0, u_sym)
        rl["ArenaRimCyanR"].color  = (lerp(0.42, 1.00, u_sym), lerp(0.72, 0.72, u_sym), lerp(1.00, 0.44, u_sym))
        rl["ArenaRimCyanR"].energy = lerp(1050.0, 1350.0, u_sym)

    # Synchronized ocean sway on 2,100 crowd penlights (3 phase-offset wave groups!)
    for gi, op in enumerate(arena_info["penlight_groups"]):
        ph = gi * 1.15
        op.location = (
            0.34 * math.sin(dt * 3.8 + ph),
            0.0,
            0.18 * math.sin(dt * 7.6 + ph),
        )
        op.rotation_euler = (0.0, math.radians(2.2 * math.sin(dt * 3.8 + ph)), 0.0)

    # Floating bokeh confetti drift upward gently across arena - hide cleanly during serene End Title sky tilt (t >= 85.05s)!
    hide_cf = (t >= 85.05)
    for ci, ocf in enumerate(arena_info["confetti_groups"]):
        ocf.hide_render = hide_cf
        ocf.hide_viewport = hide_cf
        ocf.location = (
            0.48 * math.sin(dt * (0.55 + 0.22 * ci) + ci),
            0.32 * math.cos(dt * (0.48 + 0.18 * ci)),
            ((dt * (0.55 + 0.20 * ci) + ci * 2.5) % 8.0) - 2.0,
        )

    # Distant twilight sky star-motes gently ascending during serene End Title sky drift (t >= 84.60s!)
    osm = arena_info.get("sky_motes")
    if osm is not None:
        show_sm = (t >= 84.60)
        osm.hide_render = not show_sm
        osm.hide_viewport = not show_sm
        if show_sm:
            dt_e = t - 84.60
            osm.location = (0.35 * math.sin(dt_e * 0.45), 0.18 * math.cos(dt_e * 0.35), 0.42 * dt_e)
