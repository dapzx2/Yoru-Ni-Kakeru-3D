import bpy
import bmesh
import glob
import math
import os
import random
from mathutils import Vector, Matrix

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

def cubic_bezier_ease(x1, y1, x2, y2, u):
    """Exact CSS / After Effects / Alight Motion cubic-bezier(x1,y1,x2,y2) speed-graph solver."""
    u = clamp01(u)
    if u <= 0.0:
        return 0.0
    if u >= 1.0:
        return 1.0
    ax = 3.0 * x1 - 3.0 * x2 + 1.0
    bx = 3.0 * x2 - 6.0 * x1
    cx = 3.0 * x1
    t = u
    for _ in range(6):
        xt = ((ax * t + bx) * t + cx) * t - u
        dx = (3.0 * ax * t + 2.0 * bx) * t + cx
        if abs(dx) < 1e-6:
            break
        t = clamp01(t - xt / dx)
    ay = 3.0 * y1 - 3.0 * y2 + 1.0
    by = 3.0 * y2 - 6.0 * y1
    cy = 3.0 * y1
    return ((ay * t + by) * t + cy) * t

def ease_whip_in(x):
    """Alight Motion / FluidMotionEngine blistering launch -> silky zero-jerk drift landing (for 3D typography)."""
    return cubic_bezier_ease(0.05, 0.96, 0.14, 1.0, x)

def ease_whip_out(x):
    """Alight Motion / FluidMotionEngine smooth accelerating departure."""
    return cubic_bezier_ease(0.84, 0.0, 0.96, 0.18, x)

def ease_silk(x):
    """Editorial long silky glide with gentle midpoint float and zero harsh stops."""
    return cubic_bezier_ease(0.32, 0.0, 0.18, 1.0, x)

def ease_arrive(x):
    """Fluid cinema deceleration into continuous floating hold."""
    return cubic_bezier_ease(0.12, 0.92, 0.22, 1.0, x)

def ease_typo_in(x):
    """V16 editorial readable entrance curve: dynamic launch with visible 3D deceleration into crisp hold."""
    return cubic_bezier_ease(0.20, 0.92, 0.32, 1.0, x)

def ease_typo_out(x):
    """V16 editorial visible departure curve: 3D exit motion develops clearly before final taper."""
    return cubic_bezier_ease(0.55, 0.0, 0.85, 0.38, x)

def ease_editorial_in(x):
    """V20 calm cinema entrance curve (v0 ~ 1.73x, 50% @26%, 80% @48%): ZERO jump-scare pop-in!"""
    return cubic_bezier_ease(0.22, 0.38, 0.28, 1.00, x)

def ease_editorial_out(x):
    """V20 calm cinema departure curve: gentle velvet drift out without abrupt vanishing."""
    return cubic_bezier_ease(0.42, 0.00, 0.72, 0.42, x)

def ease_cinema_slider(x):
    """V20 tripod/dolly slider velocity profile: silky constant glide with whisper-soft shot edge feathering."""
    x = clamp01(x)
    return 0.78 * x + 0.22 * smootherstep(x)

def cam_whip_in(x):
    """Cinema-calibrated asymmetric fast entry -> continuous floating drift (v_peak <= 2.4x, v_end > 0)."""
    x = clamp01(x)
    return 0.18 * x + 0.82 * cubic_bezier_ease(0.24, 0.66, 0.34, 1.0, x)

def cam_whip_out(x):
    """Cinema-calibrated continuous drift -> smooth accelerating exit (v_start > 0, v_peak <= 2.4x)."""
    x = clamp01(x)
    return 0.18 * x + 0.82 * cubic_bezier_ease(0.66, 0.0, 0.76, 0.34, x)

def cam_silk(x):
    """Cinema-calibrated silky glide with non-zero endpoint floor (ZERO dead-stop braking!)."""
    x = clamp01(x)
    return 0.28 * x + 0.72 * cubic_bezier_ease(0.38, 0.0, 0.24, 1.0, x)

def cam_arrive(x):
    """Cinema-calibrated smooth deceleration settling into gentle living drift."""
    x = clamp01(x)
    return 0.22 * x + 0.78 * cubic_bezier_ease(0.28, 0.62, 0.42, 1.0, x)

def am_cam_glide(x):
    """Alight Motion buttery asymmetric glide: C1 flow floor 0.70, gentle ~1.25x swell, long Out-Quint settle (ZERO spikes, ZERO JJ!)."""
    x = clamp01(x)
    return 0.70 * x + 0.30 * cubic_bezier_ease(0.38, 0.00, 0.22, 1.00, x)

def am_cam_settle(x):
    """C1 continuous residual drift for lyric reading windows: silky 1.09x -> 0.82x floating settle (never dead-stops!)."""
    x = clamp01(x)
    return 0.82 * x + 0.18 * cubic_bezier_ease(0.28, 0.42, 0.38, 1.00, x)

def am_cam_snap(x):
    """Alight Motion 130-BPM inter-clause snap: 0.44 bezier weight, v_peak <= 1.64x, long smooth landing (ZERO JJ!)."""
    x = clamp01(x)
    return 0.56 * x + 0.44 * cubic_bezier_ease(0.46, 0.00, 0.30, 1.00, x)

def catmull_rom(p0, p1, p2, p3, u):
    u2 = u * u
    u3 = u2 * u
    return 0.5 * (
        (2.0 * p1)
        + (-p0 + p2) * u
        + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * u2
        + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * u3
    )

def centripetal_catmull_rom(p0, p1, p2, p3, u, alpha=0.5):
    """Barry-Goldman centripetal Catmull-Rom (alpha=0.5): mathematically guaranteed 0 cusps, 0 loops, 0 overshoot!"""
    u = clamp01(u)
    def _knot(ti, pa, pb):
        d = (pb - pa).length
        return ti + max(1e-4, d) ** alpha
    t0 = 0.0
    t1 = _knot(t0, p0, p1)
    t2 = _knot(t1, p1, p2)
    t3 = _knot(t2, p2, p3)
    t = t1 + (t2 - t1) * u
    A1 = p0 * ((t1 - t) / max(1e-6, t1 - t0)) + p1 * ((t - t0) / max(1e-6, t1 - t0))
    A2 = p1 * ((t2 - t) / max(1e-6, t2 - t1)) + p2 * ((t - t1) / max(1e-6, t2 - t1))
    A3 = p2 * ((t3 - t) / max(1e-6, t3 - t2)) + p3 * ((t - t2) / max(1e-6, t3 - t2))
    B1 = A1 * ((t2 - t) / max(1e-6, t2 - t0)) + A2 * ((t - t0) / max(1e-6, t2 - t0))
    B2 = A2 * ((t3 - t) / max(1e-6, t3 - t1)) + A3 * ((t - t1) / max(1e-6, t3 - t1))
    return B1 * ((t2 - t) / max(1e-6, t2 - t1)) + B2 * ((t - t1) / max(1e-6, t2 - t1))

def eval_keyed_spline(keys, t, vec=True, centripetal=False):
    if t <= keys[0][0]:
        return Vector(keys[0][1]) if vec else keys[0][1]
    if t >= keys[-1][0]:
        return Vector(keys[-1][1]) if vec else keys[-1][1]
    for i in range(len(keys) - 1):
        t0, v0, mode = keys[i]
        t1, v1, _    = keys[i + 1]
        if t0 <= t <= t1:
            raw_u = clamp01((t - t0) / max(1e-5, t1 - t0))
            if mode == 'cut':
                return Vector(v0) if vec else v0
            elif mode == 'am_glide':
                u = am_cam_glide(raw_u)
            elif mode == 'am_settle':
                u = am_cam_settle(raw_u)
            elif mode == 'am_snap':
                u = am_cam_snap(raw_u)
            elif mode == 'whip_in':
                u = cam_whip_in(raw_u)
            elif mode == 'whip_out':
                u = cam_whip_out(raw_u)
            elif mode == 'silk':
                u = cam_silk(raw_u)
            elif mode == 'arrive':
                u = cam_arrive(raw_u)
            elif mode == 'flow':
                u = raw_u
            elif mode == 'whip':
                u = ease_in_out_expo(raw_u)
            elif mode == 'quint':
                u = ease_in_out_quint(raw_u)
            elif mode == 'smooth':
                u = smootherstep(raw_u)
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
            if centripetal:
                # Mirror phantom endpoints cleanly at start/end of spline so tangents never collapse
                if i == 0:
                    p0 = p1 - (p2 - p1)
                if i + 2 >= len(keys):
                    p3 = p2 + (p2 - p1)
                return centripetal_catmull_rom(p0, p1, p2, p3, u, alpha=0.5)
            # Clamp neighbor control points cleanly (allows silky continuous C1 arcs without recoil!)
            clamp_fac = 1.45 if mode in ('flow', 'silk', 'whip_in', 'whip_out', 'arrive', 'am_glide', 'am_settle', 'am_snap') else 1.2
            d_prev = (p1 - p0).length
            d_next = (p3 - p2).length
            if d_prev > seg_len * clamp_fac:
                p0 = p1 - (p1 - p0).normalized() * (seg_len * clamp_fac)
            if d_next > seg_len * clamp_fac:
                p3 = p2 + (p3 - p2).normalized() * (seg_len * clamp_fac)
            return catmull_rom(p0, p1, p2, p3, u)
    return Vector(keys[-1][1]) if vec else keys[-1][1]

def build_am_buttery_track(pos_keys, look_keys, roll_keys, lens_eval_fn, t_start, t_end,
                           tau_fn=None, breath_fn=None, banking_fn=None, sim_hz=240,
                           max_roll_deg=4.8, max_bank_deg=2.6, bank_gain=0.055):
    """
    Opt-in Alight Motion 'Buttery Silk' Camera Track Builder (0% diff to Act III-IV):
    1. Evaluates centripetal Catmull-Rom (alpha=0.5) + asymmetric AM speed graphs (am_glide / am_settle).
    2. Runs a deterministic 240Hz critically-damped 2nd-order look-at follow-through spring (FPS-invariant!).
       When tau_fn(t) -> 0 (e.g. MacBook click or 22.20s Act seam), output blends to exact target (0.0000m error!).
    3. Adds whisper-soft multi-harmonic Steadicam breathing & subtle velocity-coupled micro-banking.
    """
    dt = 1.0 / float(sim_hz)
    t0_sim = min(float(t_start), float(pos_keys[0][0]))
    t1_sim = max(float(t_end), float(pos_keys[-1][0])) + 0.10
    n_steps = int(math.ceil((t1_sim - t0_sim) * sim_hz)) + 2

    raw_pos  = [eval_keyed_spline(pos_keys,  t0_sim + k * dt, vec=True,  centripetal=True) for k in range(n_steps)]
    raw_look = [eval_keyed_spline(look_keys, t0_sim + k * dt, vec=True,  centripetal=True) for k in range(n_steps)]
    raw_roll = [eval_keyed_spline(roll_keys, t0_sim + k * dt, vec=False, centripetal=False) for k in range(n_steps)]
    raw_lens = [float(lens_eval_fn(t0_sim + k * dt)) for k in range(n_steps)]

    out_pos  = []
    out_look = []
    out_roll = []
    out_lens = raw_lens

    l_pos = raw_look[0].copy()
    l_vel = (raw_look[min(1, n_steps - 1)] - raw_look[0]) / dt
    bank_cur = 0.0

    for k in range(n_steps):
        t = t0_sim + k * dt
        p = raw_pos[k]
        tgt = raw_look[k]
        tgt_vel = (raw_look[min(n_steps - 1, k + 1)] - raw_look[max(0, k - 1)]) / (dt * (2.0 if 0 < k < n_steps - 1 else 1.0))

        tau = float(tau_fn(t)) if tau_fn is not None else 0.065
        if tau <= 1e-4:
            l_pos = tgt.copy()
            l_vel = tgt_vel.copy()
            l_out = tgt.copy()
        else:
            omega = 2.0 / max(0.012, tau)
            # Critically-damped 2nd-order spring tracking moving target (zero steady-state lag, silky corner follow-through!)
            acc = (tgt - l_pos) * (omega * omega) + (tgt_vel - l_vel) * (2.0 * omega)
            l_vel = l_vel + acc * dt
            l_pos = l_pos + l_vel * dt
            tau_blend = clamp01(tau / 0.020)
            l_out = vlerp(tgt, l_pos, tau_blend)

        fwd = (l_out - p)
        fwd = fwd.normalized() if fwd.length > 1e-5 else Vector((0.0, 1.0, 0.0))
        cam_rot = fwd.to_track_quat('-Z', 'Y').to_matrix().to_4x4()
        cam_right = (cam_rot @ Vector((1.0, 0.0, 0.0))).normalized()
        cam_up    = (cam_rot @ Vector((0.0, 1.0, 0.0))).normalized()

        # Velocity-coupled lateral banking (opt-in max_bank_deg; default 2.6 deg -> 0% diff to Act III-IV!)
        b_bank_w = float(banking_fn(t)) if banking_fn is not None else 0.0
        if 0 < k < n_steps - 1 and b_bank_w > 1e-4:
            p_acc = (raw_pos[k + 1] - 2.0 * raw_pos[k] + raw_pos[k - 1]) / (dt * dt)
            lat_a = p_acc.dot(cam_right)
            bank_tgt = max(-float(max_bank_deg), min(float(max_bank_deg), -lat_a * float(bank_gain))) * b_bank_w
        else:
            bank_tgt = 0.0
        bank_cur += (bank_tgt - bank_cur) * clamp01(dt / 0.14)

        # Whisper-soft multi-harmonic Steadicam micro-breathing (<= 1.6cm pos, <= 0.14 deg roll -> <0.12px smear!)
        bw = float(breath_fn(t)) if breath_fn is not None else 0.0
        if bw > 1e-4:
            px_b = (0.012 * math.sin(t * 1.72 + 0.40) + 0.005 * math.sin(t * 2.81 + 1.30)) * bw
            pz_b = (0.011 * math.sin(t * 1.38 + 1.90) + 0.004 * math.sin(t * 2.37 + 0.50)) * bw
            p_out = p + cam_right * px_b + cam_up * pz_b
            r_b = 0.14 * math.sin(t * 1.55 + 0.80) * bw
        else:
            p_out = p.copy()
            r_b = 0.0

        r_out = max(-float(max_roll_deg), min(float(max_roll_deg), raw_roll[k] + bank_cur + r_b))
        out_pos.append(p_out)
        out_look.append(l_out)
        out_roll.append(r_out)

    def _eval(t_sec):
        f_idx = (float(t_sec) - t0_sim) * sim_hz
        if f_idx <= 0.0:
            return out_pos[0].copy(), out_look[0].copy(), out_roll[0], out_lens[0]
        if f_idx >= n_steps - 1:
            return out_pos[-1].copy(), out_look[-1].copy(), out_roll[-1], out_lens[-1]
        i0 = int(f_idx)
        frac = f_idx - i0
        return (
            vlerp(out_pos[i0], out_pos[i0 + 1], frac),
            vlerp(out_look[i0], out_look[i0 + 1], frac),
            lerp(out_roll[i0], out_roll[i0 + 1], frac),
            lerp(out_lens[i0], out_lens[i0 + 1], frac),
        )

    return _eval

def resolve_multicut_shots(shots_spec, fps, t_start=0.0, total_frames=None):
    """
    V20 Cinema Multi-Cut Shot Resolver:
    Snaps every Hard Cut boundary to exact integer frame indices across ANY FPS (24/30/60) so
    Blender NEVER evaluates sub-frames across two shots!
    """
    resolved = []
    cur_fr = 0
    n_shots = len(shots_spec)
    for idx_s, spec in enumerate(shots_spec):
        is_last = (idx_s == n_shots - 1)
        if is_last and total_frames is not None:
            fr_end = int(total_frames)
        else:
            fr_end = int(round((float(spec["t_end"]) - float(t_start)) * float(fps)))
        if fr_end < cur_fr:
            fr_end = cur_fr
        s_copy = dict(spec)
        s_copy["index"] = idx_s
        s_copy["fr_start"] = cur_fr
        s_copy["fr_end"] = fr_end
        s_copy["t_start_fr"] = float(t_start) + cur_fr / float(fps)
        s_copy["t_end_fr"] = float(t_start) + fr_end / float(fps)
        resolved.append(s_copy)
        cur_fr = fr_end + 1
    return resolved

def eval_multicut_camera(resolved_shots, t_sec=None, fr_int=None, fps=60, t_start=0.0):
    """
    Per-shot isolated cinema camera evaluator (ZERO spline bleeding across Hard Cuts!).
    Supports both multi-key spline shots (pos_keys/look_keys/roll_keys/lens_keys) and
    clean cinema slider shots (pos=(p0,p1), look=(l0,l1), roll=(r0,r1), lens=(f0,f1)).
    """
    if fr_int is None:
        fr_int = int(round((float(t_sec) - float(t_start)) * float(fps)))
    if t_sec is None:
        t_sec = float(t_start) + fr_int / float(fps)

    shot = resolved_shots[-1]
    if fr_int <= resolved_shots[0]["fr_end"]:
        shot = resolved_shots[0]
    else:
        for s in resolved_shots:
            if s["fr_start"] <= fr_int <= s["fr_end"]:
                shot = s
                break

    if "pos_keys" in shot:
        pos  = eval_keyed_spline(shot["pos_keys"],  t_sec, vec=True)
        look = eval_keyed_spline(shot["look_keys"], t_sec, vec=True)
        roll = eval_keyed_spline(shot["roll_keys"], t_sec, vec=False)
        lens = eval_keyed_spline(shot["lens_keys"], t_sec, vec=False)
    else:
        span = max(1e-5, shot["t_end_fr"] - shot["t_start_fr"])
        u_raw = clamp01((t_sec - shot["t_start_fr"]) / span)
        em = shot.get("ease", "cinema")
        if em == "linear":
            u = u_raw
        elif em == "smooth":
            u = smootherstep(u_raw)
        elif em == "silk":
            u = cam_silk(u_raw)
        elif em == "arrive":
            u = cam_arrive(u_raw)
        else:
            u = ease_cinema_slider(u_raw)
        p0, p1 = shot["pos"]
        l0, l1 = shot["look"]
        r0, r1 = shot.get("roll", (0.0, 0.0))
        f0, f1 = shot.get("lens", (35.0, 35.0))
        pos  = vlerp(p0, p1, u)
        look = vlerp(l0, l1, u)
        roll = lerp(r0, r1, u)
        if abs(f1 - f0) < 1e-6:
            lens = float(f0)
        else:
            lens = float(f0) * ((float(f1) / float(f0)) ** u)

    breath = float(shot.get("breath", 0.0))
    if breath > 1e-5:
        span_b = max(1e-5, shot["t_end_fr"] - shot["t_start_fr"])
        u_b = clamp01((t_sec - shot["t_start_fr"]) / span_b)
        b_env = smootherstep(u_b / 0.15) * (1.0 - smootherstep((u_b - 0.85) / 0.15))
        pos = pos + Vector((breath * math.sin(t_sec * 0.95), 0.0, breath * 0.72 * math.cos(t_sec * 0.78))) * b_env
        roll = roll + (breath * 8.0) * math.sin(t_sec * 0.70) * b_env

    return pos, look, roll, lens, shot

def build_multicut_camera(cam_obj, cam_data, shots_spec, fps, t_start, total_frames, focus_dist_fn):
    """
    V20 Production Multi-Cut Cycles Camera Builder:
    1) Snaps every Hard Cut to an exact integer frame (CUT_FR).
    2) Evaluates each shot independently (ZERO spline bleeding across cuts).
    3) Resets Euler continuity cleanly on every post-cut frame (CUT_FR + 1) -> ZERO gimbal wrap!
    4) Locks CONSTANT F-curve interpolation strictly on every CUT_FR (LINEAR intra-shot).
    5) Returns mb_guard_frames = cut_frames | post_cut_frames for 2-frame Cycles Motion Blur guard.
    """
    resolved = resolve_multicut_shots(shots_spec, fps=fps, t_start=t_start, total_frames=total_frames)
    cut_frames = {s["fr_end"] for s in resolved[:-1]}
    post_cut_frames = {c + 1 for c in cut_frames}
    mb_guard_frames = cut_frames | post_cut_frames

    if cam_obj.animation_data:
        cam_obj.animation_data_clear()
    if cam_data.animation_data:
        cam_data.animation_data_clear()

    prev_eul = None
    for fr in range(0, int(total_frames) + 2):
        t = float(t_start) + fr / float(fps)
        pos, look, roll_deg, lens, shot = eval_multicut_camera(
            resolved, t_sec=t, fr_int=fr, fps=fps, t_start=t_start
        )
        roll = math.radians(roll_deg)
        fwd = (look - pos).normalized()
        rot_m = fwd.to_track_quat('-Z', 'Y').to_matrix().to_4x4() @ Matrix.Rotation(roll, 4, 'Z')
        if fr in post_cut_frames:
            prev_eul = None
        eul = rot_m.to_euler('XYZ', prev_eul) if prev_eul is not None else rot_m.to_euler('XYZ')
        prev_eul = eul.copy()
        cam_obj.location = pos
        cam_obj.rotation_euler = eul
        cam_data.lens = lens
        cam_data.dof.focus_distance = focus_dist_fn(t, fr, pos, look, shot)
        cam_obj.keyframe_insert("location", frame=fr)
        cam_obj.keyframe_insert("rotation_euler", frame=fr)
        cam_data.keyframe_insert("lens", frame=fr)
        cam_data.dof.keyframe_insert("focus_distance", frame=fr)

    for anim_owner in (cam_obj, cam_data):
        if anim_owner.animation_data and anim_owner.animation_data.action:
            for fc in anim_owner.animation_data.action.fcurves:
                for kp in fc.keyframe_points:
                    fr_k = int(round(kp.co.x))
                    kp.interpolation = 'CONSTANT' if fr_k in cut_frames else 'LINEAR'
                fc.update()

    return {
        "resolved": resolved,
        "cut_frames": cut_frames,
        "post_cut_frames": post_cut_frames,
        "mb_guard_frames": mb_guard_frames,
        "by_name": {s["name"]: s for s in resolved},
    }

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
        nt.links.new(col_sock, bsdf.inputs["Base Color"])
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
    """Crisp OLED display shader compatible with Cycles & EEVEE."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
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
                        glass_rough=0.16, coat_wt=0.10, spec_lvl=0.10, vignette=0.12):
    """
    V10B ANTI-REFLECTIVE PHYSICAL OLED GLASS SHADER (Apple Liquid Retina AR / Anti-Glare OLED TV):
    Real Principled BSDF dark glass substrate with controlled low-glare Fresnel sheen + bezel edge AO vignette
    + crisp video emission (subtle physical glass integration, ZERO blinding mirror washout!).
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
    fres = nt.nodes.new("ShaderNodeFresnel"); fres.inputs["IOR"].default_value = 1.48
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

    nt.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
    nt.links.new(em_m2.outputs["Value"], bsdf.inputs["Emission Strength"])

    fade_v = nt.nodes.new("ShaderNodeValue"); fade_v.outputs[0].default_value = alpha
    mul_a = nt.nodes.new("ShaderNodeMath"); mul_a.operation = 'MULTIPLY'
    nt.links.new(tex.outputs["Alpha"], mul_a.inputs[0])
    nt.links.new(fade_v.outputs[0], mul_a.inputs[1])
    nt.links.new(mul_a.outputs["Value"], mix_s.inputs["Fac"])
    nt.links.new(trans.outputs["BSDF"], mix_s.inputs[1])
    nt.links.new(bsdf.outputs["BSDF"], mix_s.inputs[2])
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
                     scale=1.0, center_xy=True, ground_z=True, pick_mesh_indices=None):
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
    if pts:
        cx = 0.5 * (min(p.x for p in pts) + max(p.x for p in pts)) if center_xy else 0.0
        cy = 0.5 * (min(p.y for p in pts) + max(p.y for p in pts)) if center_xy else 0.0
        mz = min(p.z for p in pts) if ground_z else 0.0
        off = Vector((-cx, -cy, -mz))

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
    holder.scale = (scale, scale, scale) if isinstance(scale, (int, float)) else scale
    if parent:
        holder.parent = parent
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
            link_obj(d, col)
            d.parent = dst_parent
            d.matrix_parent_inverse = ch.matrix_parent_inverse.copy()
            d.location = ch.location.copy()
            d.rotation_mode = ch.rotation_mode
            d.rotation_euler = ch.rotation_euler.copy()
            d.rotation_quaternion = ch.rotation_quaternion.copy()
            d.scale = ch.scale.copy()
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
                     spill_color=None, spill_energy=0.0, skip_bezel=False):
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
            name + "_SMat", image_path=image_path, emission_strength=emission_strength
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
    r_in, r_out = max(0.05, radius - ring_width), radius
    iv = [bm.verts.new((r_in * math.cos(2*math.pi*i/segs), 0.0, r_in * math.sin(2*math.pi*i/segs))) for i in range(segs)]
    ov = [bm.verts.new((r_out * math.cos(2*math.pi*i/segs), 0.0, r_out * math.sin(2*math.pi*i/segs))) for i in range(segs)]
    for i in range(segs):
        j = (i + 1) % segs
        bm.faces.new((iv[i], ov[i], ov[j], iv[j]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh); bm.free()
    obj = bpy.data.objects.new(name, mesh)
    link_obj(obj, col)
    mat = bpy.data.materials.new(name + "_Mat")
    mat.use_nodes = True
    nt = mat.node_tree; nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (0.78, 0.86, 1.0, 1.0)
    em.inputs["Strength"].default_value = 1.35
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
def build_youtube_intro_studio(col, cc0_dir, parent, yt_w=5.38, yt_h=3.455, tex_assets_dir=None, portal_mode=False):
    """
    V12 APPLE COMMERCIAL-GRADE 92K-VERTEX MACBOOK PRO 3D STUDIO:
    - ZERO overblown white keycap gap glow (MBPKeyUnderGlow deleted; ONLY sculpted 3D QWERTY legends on Object_10
      emit subtle authentic 0.52 Apple backlit glow; Object_66 speaker grilles stay pure matte black!)
    - Real CNC micro-bead-blasted Space Gray anodized aluminum (fine micro-grain bump + crisp metallic sheen, ZERO candle wax!)
    - Real lived-in Tokyo late-night walnut desk studio with warm glowing architect desk lamp, fluted timber wall,
      floating oak shelf with books & framed MV print (ZERO pitch-black void, ZERO cheesy floating bokeh dots!)
    """
    mod_dir = os.path.join(cc0_dir, "models")
    tex_dir = os.path.join(cc0_dir, "textures")
    rng = random.Random(20260410)

    # Real MacBook Pro GLB exact screen dimensions & tilt (measured directly from Object_123 vertices)
    mbp_glb = os.path.join(cc0_dir, "macbook_pro", "macbook-source.glb")
    mbp_scale = yt_w / 34.385
    scr_h_real = 22.120 * mbp_scale
    scr_cy = 16.9330 * mbp_scale
    scr_cz = 11.6865 * mbp_scale
    z_mbp_bot = (-1.0662 * mbp_scale) - scr_cz
    z_desk = z_mbp_bot - 0.022

    def sbox(nm, loc, scl, mt, bev=0.0, rot=(0, 0, 0), prt=parent):
        bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1.0)
        for v in bm.verts: v.co.x *= scl[0]; v.co.y *= scl[1]; v.co.z *= scl[2]
        m = bpy.data.meshes.new(nm); bm.to_mesh(m); bm.free()
        o = bpy.data.objects.new(nm, m); o.location = loc; o.rotation_euler = rot
        o.data.materials.append(mt)
        if bev > 0:
            bv = o.modifiers.new("B", 'BEVEL'); bv.width = bev; bv.segments = 2; set_smooth(m)
        link_obj(o, col); o.parent = prt
        return o

    def rounded_slab(nm, loc, w_s, d_s, h_s, rad, mt, prt=parent, segs=8):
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
        o = bpy.data.objects.new(nm, m); o.location = loc; o.data.materials.append(mt)
        bv_m = o.modifiers.new("Chamfer", 'BEVEL'); bv_m.width = min(0.018, h_s * 0.22); bv_m.segments = 2
        link_obj(o, col); o.parent = prt
        return o

    # 1. Velvety Soft Matte Oiled Walnut Wood Desk (ZERO shiny glare!) + Ultra-Matte Wool Felt Desk Mat!
    mat_desk = make_cc0_pbr_mat(
        "YTStudioDesk", os.path.join(tex_dir, "plank_flooring_02"),
        scale=(0.38, 0.38, 0.38), tint=(0.155, 0.095, 0.058, 1.0), tint_fac=0.68,
        rough_mult=1.05, rough_add=0.26, normal_str=0.80, coat=0.0, coat_rough=0.60
    )
    bm_dk = bmesh.new(); bmesh.ops.create_grid(bm_dk, x_segments=1, y_segments=1, size=1.0)
    m_dk = bpy.data.meshes.new("YTDeskM"); bm_dk.to_mesh(m_dk); bm_dk.free()
    o_dk = bpy.data.objects.new("YTDesk", m_dk)
    if portal_mode:
        # Clamp strictly BEFORE AptFloor (Y_local <= +2.30 -> world Y <= 8.50 < 8.63 -> 0% floor coplanar Z-fighting!)
        o_dk.location = (0.0, -3.55, z_desk)
        o_dk.scale = (24.0, 5.85, 1.0)
    else:
        o_dk.location = (0.0, -0.6, z_desk)
        o_dk.scale = (24.0, 15.0, 1.0)
    o_dk.data.materials.append(mat_desk)
    link_obj(o_dk, col); o_dk.parent = parent

    # Ultra-soft charcoal-wool desk mat with subtle procedural micro-felt grain (ZERO glossy glare!)
    mat_deskmat = bpy.data.materials.new("YTDeskMatWool")
    mat_deskmat.use_nodes = True
    dm_nt = mat_deskmat.node_tree
    dm_bsdf = dm_nt.nodes["Principled BSDF"]
    dm_bsdf.inputs["Base Color"].default_value = (0.044, 0.050, 0.064, 1.0)
    dm_bsdf.inputs["Roughness"].default_value = 0.97
    dm_bsdf.inputs["Sheen Weight"].default_value = 0.68
    dm_bsdf.inputs["Specular IOR Level"].default_value = 0.05
    dm_tc = dm_nt.nodes.new("ShaderNodeTexCoord")
    dm_ns = dm_nt.nodes.new("ShaderNodeTexNoise"); dm_ns.inputs["Scale"].default_value = 220.0; dm_ns.inputs["Detail"].default_value = 10.0
    dm_bp = dm_nt.nodes.new("ShaderNodeBump"); dm_bp.inputs["Strength"].default_value = 0.22; dm_bp.inputs["Distance"].default_value = 0.004
    dm_nt.links.new(dm_tc.outputs["Object"], dm_ns.inputs["Vector"])
    dm_nt.links.new(dm_ns.outputs["Fac"], dm_bp.inputs["Height"])
    dm_nt.links.new(dm_bp.outputs["Normal"], dm_bsdf.inputs["Normal"])
    rounded_slab("YTDeskMat", (0.45, -2.15, z_desk + 0.011), 10.40, 5.80, 0.022, 0.24, mat_deskmat, prt=parent)

    # 2. Lived-In Tokyo Midnight Bedroom Wall: Warm-Lit Architectural Slate Plaster + Walnut Acoustic Slats + Floating Shelf!
    mat_bgwall = make_cc0_pbr_mat(
        "YTStudioWall", os.path.join(tex_dir, "painted_plaster_wall"),
        scale=(0.35, 0.35, 0.35), tint=(0.075, 0.105, 0.165, 1.0), tint_fac=0.86,
        rough_mult=0.95, rough_add=0.08, normal_str=0.88, coat=0.0
    )
    wall_y = 2.45 if portal_mode else 4.80
    slat_y = wall_y - 0.18
    shelf_y = wall_y - 0.62 if portal_mode else 4.05
    led_y   = wall_y - 0.28 if portal_mode else 4.48
    art_y   = wall_y - 0.44 if portal_mode else 4.28
    portal_open_val = None
    portal_shutter = None
    portal_rear_wall_objs = []

    if portal_mode:
        # Real rectangular portal aperture strictly behind MacBook lid (|X|<2.58, Z[-1.58,+1.64]) -> 0% visible at 0..2.9s,
        # opens straight into 3D Japanese 1K Apartment behind the screen as camera flies THROUGH the display!
        ap_hx, ap_z0, ap_z1 = 2.58, -1.58, 1.64
        portal_rear_wall_objs.extend([
            sbox("YTBackWallL", (-(14.0 + ap_hx) * 0.5, wall_y, 1.2), (14.0 - ap_hx, 0.3, 14.0), mat_bgwall),
            sbox("YTBackWallR", ( (14.0 + ap_hx) * 0.5, wall_y, 1.2), (14.0 - ap_hx, 0.3, 14.0), mat_bgwall),
            sbox("YTBackWallT", (0.0, wall_y, (8.2 + ap_z1) * 0.5), (ap_hx * 2.0 + 0.04, 0.3, 8.2 - ap_z1), mat_bgwall),
            sbox("YTBackWallB", (0.0, wall_y, (-5.8 + ap_z0) * 0.5), (ap_hx * 2.0 + 0.04, 0.3, ap_z0 - (-5.8)), mat_bgwall),
        ])
    else:
        sbox("YTBackWall", (0.0, wall_y, 1.2), (28.0, 0.3, 14.0), mat_bgwall)
    mat_slat = make_cc0_pbr_mat(
        "YTSlatWalnut", os.path.join(tex_dir, "plank_flooring_02"),
        scale=(0.45, 0.45, 0.45), tint=(0.12, 0.072, 0.045, 1.0), tint_fac=0.74,
        rough_mult=0.78, normal_str=0.70, coat=0.05
    )
    for sx_i in range(-12, 13):
        sx_pos = sx_i * 0.56
        if portal_mode and abs(sx_pos) < 2.66:
            portal_rear_wall_objs.append(sbox(f"YTSlatT_{sx_i}", (sx_pos, slat_y, (6.95 + 1.68) * 0.5), (0.20, 0.09, 6.95 - 1.68), mat_slat, bev=0.010))
            portal_rear_wall_objs.append(sbox(f"YTSlatB_{sx_i}", (sx_pos, slat_y, (-4.55 + (-1.62)) * 0.5), (0.20, 0.09, (-1.62) - (-4.55)), mat_slat, bev=0.010))
        else:
            _o_sl = sbox(f"YTSlat_{sx_i}", (sx_pos, slat_y, 1.2), (0.20, 0.09, 11.5), mat_slat, bev=0.010)
            if portal_mode:
                portal_rear_wall_objs.append(_o_sl)
    # Floating dark-walnut desk wall shelf + curated Japanese books & framed Official MV art (natural depth, ZERO floating bokeh dots!)
    _o_shf = sbox("YTWallShelf", (0.0, shelf_y, 2.35), (13.6, 0.95, 0.14), mat_slat, bev=0.014)
    mat_shelf_led = make_pbr_mat("YTShelfBiasLED", (1.0, 0.78, 0.64, 1.0), 0.0, 0.2, 0.0,
                                 emission=(1.0, 0.76, 0.58, 1.0), emission_str=3.4)
    _o_led = sbox("YTShelfLEDStrip", (0.0, led_y, 2.26), (12.8, 0.04, 0.03), mat_shelf_led)
    _o_bks = import_cc0_model("YTShelfBooksL", os.path.join(mod_dir, "book_encyclopedia_set_01"), col, parent=parent,
                     location=(-4.65, shelf_y - 0.05, 2.42), rotation=(0.0, 0.0, math.radians(8.0)), scale=3.85)
    _o_vas = import_cc0_model("YTShelfVaseR", os.path.join(mod_dir, "ceramic_vase_01"), col, parent=parent,
                     location=( 4.55, shelf_y - 0.07, 2.42), rotation=(0.0, 0.0, math.radians(-18.0)), scale=3.10)
    if portal_mode:
        portal_rear_wall_objs.extend([o for o in (_o_shf, _o_led, _o_bks, _o_vas) if o is not None])
    if tex_assets_dir:
        fp_yt_art = os.path.join(tex_assets_dir, "mv_clips", "poster_0_title.jpg")
        if os.path.exists(fp_yt_art):
            sh_art = build_oled_frame(
                "YTShelfMVPrint", col, w=2.55, h=1.44, depth=0.055, radius=0.02, bezel_pad=0.06,
                image_path=fp_yt_art, bezel_color=(0.08, 0.09, 0.11, 1.0), bezel_rough=0.35, bezel_metal=0.65,
                emission_strength=0.22
            )
            sh_art["root"].location = (3.45, art_y, 3.18)
            sh_art["root"].rotation_euler = (math.radians(-6.0), 0.0, math.radians(-8.0))
            sh_art["root"].parent = parent
            if portal_mode:
                portal_rear_wall_objs.append(sh_art["root"])

    # 3. IMPORT REAL 92K-VERTEX MACBOOK PRO 3D MODEL (ALIGNED WITH SCREEN CENTER AT ORIGIN!)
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

    # Dedicated Cycles Light-Linking Collection for MacBook Pro aluminum chassis (crisp speculars, ZERO OLED screen glare!)
    mbp_body_col = bpy.data.collections.new("MacBookChassisCol")
    bpy.context.scene.collection.children.link(mbp_body_col)

    before_objs = set(bpy.data.objects)
    before_mats = set(bpy.data.materials)
    if os.path.exists(mbp_glb):
        bpy.ops.import_scene.gltf(filepath=mbp_glb)
    new_mbp_objs = [o for o in bpy.data.objects if o not in before_objs]
    new_mbp_mats = [m for m in bpy.data.materials if m not in before_mats]

    mat_scr_back = make_pbr_mat("MBPScreenObsidianBack", (0.003, 0.004, 0.006, 1.0), metallic=0.0, roughness=0.55, coat=0.0, spec=0.04)
    # Subtle authentic Apple white LED keycap legend glow (ONLY assigned to sculpted QWERTY glyph polys on Object_10!)
    mat_kb_legend = make_pbr_mat("MBPKeyLegendBacklit", (0.94, 0.96, 1.0, 1.0), metallic=0.0, roughness=0.38, coat=0.0,
                                 emission=(0.94, 0.97, 1.0, 1.0), emission_str=0.52)

    for o in new_mbp_objs:
        link_obj(o, col)
        if o.name not in mbp_body_col.objects:
            mbp_body_col.objects.link(o)
        if o.parent is None or o.parent not in new_mbp_objs:
            o.parent = mbp_holder
        if o.name.startswith("Object_123") and o.type == 'MESH':
            o.data.materials.clear()
            o.data.materials.append(mat_scr_back)

    # Assign subtle backlit glow EXCLUSIVELY to sculpted 3D QWERTY legend faces on Object_10 (ZERO nuclear white key gaps!)
    bpy.context.view_layer.update()
    for o in new_mbp_objs:
        if o.name.startswith("Object_10") and o.type == 'MESH':
            o.data.materials.append(mat_kb_legend)
            leg_slot = len(o.data.materials) - 1
            # Use local mesh coordinates (verified exact native GLB keycap top bounds: X[-13.7,13.7], Y[-1.3,9.7], Z[0.335,0.375])
            mw_rel = mbp_holder.matrix_world.inverted() @ o.matrix_world
            n_leg = 0
            for poly in o.data.polygons:
                c_loc = mw_rel @ poly.center
                if -13.7 <= c_loc.x <= 13.7 and -1.3 <= c_loc.y <= 9.7 and 0.335 <= c_loc.z <= 0.375:
                    poly.material_index = leg_slot
                    n_leg += 1
            print(f"[MBP_V12] Assigned subtle backlit glow to {n_leg} sculpted QWERTY legend polygons on {o.name}", flush=True)

    # Helper to add authentic CNC micro-bead-blasted anodized aluminum grain (eliminates candle-wax denoiser smoothing!)
    def add_anodized_micrograin(nt, bsdf, scale=420.0, bump_str=0.015):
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

    # Refine aluminum, trackpad glass, matte keycaps & speaker grilles (ZERO wax, ZERO nuclear glow!)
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
            # Crisp matte-doff PBT black Apple chiclet keycaps with realistic subtle edge sheen
            bsdf.inputs["Base Color"].default_value = (0.012, 0.013, 0.016, 1.0)
            if bsdf.inputs["Metallic"].is_linked: nt.links.remove(bsdf.inputs["Metallic"].links[0])
            bsdf.inputs["Metallic"].default_value = 0.0
            if bsdf.inputs["Roughness"].is_linked: nt.links.remove(bsdf.inputs["Roughness"].links[0])
            bsdf.inputs["Roughness"].default_value = 0.54
            bsdf.inputs["Specular IOR Level"].default_value = 0.28
            if "Coat Weight" in bsdf.inputs: bsdf.inputs["Coat Weight"].default_value = 0.0
            continue
        if base_mname == "fNHiBfcxHUJCahl":
            # Speaker grille perforations (Object_66): pure matte recessed obsidian holes, ZERO emission!
            bsdf.inputs["Emission Strength"].default_value = 0.0
            bsdf.inputs["Metallic"].default_value = 0.0
            bsdf.inputs["Roughness"].default_value = 0.85
            continue
        if base_mname == "iyDJFXmHelnMTbD":
            # Force-Touch Trackpad (Object_32): dark satin frosted anodized glass contrasting cleanly against aluminum!
            if bsdf.inputs["Metallic"].is_linked: nt.links.remove(bsdf.inputs["Metallic"].links[0])
            if bsdf.inputs["Roughness"].is_linked: nt.links.remove(bsdf.inputs["Roughness"].links[0])
            bsdf.inputs["Base Color"].default_value = (0.14, 0.15, 0.18, 1.0)
            bsdf.inputs["Metallic"].default_value = 0.14
            bsdf.inputs["Roughness"].default_value = 0.36
            bsdf.inputs["Specular IOR Level"].default_value = 0.28
            if "Coat Weight" in bsdf.inputs:
                bsdf.inputs["Coat Weight"].default_value = 0.0
            continue
        if base_mname in preserve_mats:
            continue
        # Velvety Soft Bead-Blasted Matte Apple Space Gray Aluminum (ZERO glowing white bezel rim, ZERO shiny glare!)
        bc_in = bsdf.inputs["Base Color"]
        if bc_in.is_linked:
            src_sock = bc_in.links[0].from_socket
            nt.links.remove(bc_in.links[0])
            mx_sg = nt.nodes.new("ShaderNodeMix")
            mx_sg.data_type = 'RGBA'
            mx_sg.blend_type = 'MULTIPLY'
            mx_sg.inputs[0].default_value = 1.0
            mx_sg.inputs[7].default_value = (0.52, 0.55, 0.62, 1.0)
            nt.links.new(src_sock, mx_sg.inputs[6])
            nt.links.new(mx_sg.outputs[2], bc_in)
        else:
            c = bc_in.default_value
            bc_in.default_value = (max(0.20, c[0] * 0.56), max(0.21, c[1] * 0.58), max(0.24, c[2] * 0.64), 1.0)
        m_in = bsdf.inputs["Metallic"]
        if not m_in.is_linked:
            m_in.default_value = 0.74
        else:
            src_m = m_in.links[0].from_socket
            nt.links.remove(m_in.links[0])
            mr_m = nt.nodes.new("ShaderNodeMapRange"); mr_m.clamp = True
            mr_m.inputs["From Min"].default_value = 0.0; mr_m.inputs["From Max"].default_value = 1.0
            mr_m.inputs["To Min"].default_value = 0.22; mr_m.inputs["To Max"].default_value = 0.74
            nt.links.new(src_m, mr_m.inputs["Value"])
            nt.links.new(mr_m.outputs["Result"], m_in)
        r_in = bsdf.inputs["Roughness"]
        if not r_in.is_linked:
            r_in.default_value = max(0.38, min(0.46, r_in.default_value))
        else:
            src_r = r_in.links[0].from_socket
            nt.links.remove(r_in.links[0])
            mr_r = nt.nodes.new("ShaderNodeMapRange"); mr_r.clamp = True
            mr_r.inputs["From Min"].default_value = 0.0; mr_r.inputs["From Max"].default_value = 1.0
            mr_r.inputs["To Min"].default_value = 0.38; mr_r.inputs["To Max"].default_value = 0.46
            nt.links.new(src_r, mr_r.inputs["Value"])
            nt.links.new(mr_r.outputs["Result"], r_in)
        if "Coat Weight" in bsdf.inputs:
            bsdf.inputs["Coat Weight"].default_value = 0.0
        bsdf.inputs["Specular IOR Level"].default_value = 0.28
        add_anodized_micrograin(nt, bsdf, scale=420.0, bump_str=0.012)

    # Exact screen plane anchor aligned to the real MacBook Pro tilted display (-19.98 deg)!
    screen_anchor = bpy.data.objects.new("MBPScreen_Anchor", None)
    link_obj(screen_anchor, col)
    screen_anchor.parent = laptop_root
    screen_anchor.location = (0.0, 0.0, 0.0)
    screen_anchor.rotation_euler = (math.radians(-19.98), 0.0, 0.0)

    if portal_mode:
        # Polygon-level MacBook display-interior portal aperture shader: keeps Space Gray outer bezel 100% solid
        # while making ONLY the exact screen glass + rear aluminum lid backing behind the screen 100% transparent on portal open!
        mat_portal_ap = bpy.data.materials.new("MBP_PortalApertureMat")
        mat_portal_ap.use_nodes = True
        pnt = mat_portal_ap.node_tree; pnt.nodes.clear()
        p_out = pnt.nodes.new("ShaderNodeOutputMaterial")
        p_bsdf = pnt.nodes.new("ShaderNodeBsdfPrincipled")
        p_bsdf.inputs["Base Color"].default_value = (0.003, 0.004, 0.006, 1.0)
        p_bsdf.inputs["Roughness"].default_value = 0.55
        p_bsdf.inputs["Specular IOR Level"].default_value = 0.04
        p_tr = pnt.nodes.new("ShaderNodeBsdfTransparent")
        p_mx = pnt.nodes.new("ShaderNodeMixShader")
        portal_open_val = pnt.nodes.new("ShaderNodeValue")
        portal_open_val.outputs[0].default_value = 0.0
        pnt.links.new(portal_open_val.outputs[0], p_mx.inputs["Fac"])
        pnt.links.new(p_bsdf.outputs["BSDF"], p_mx.inputs[1])
        pnt.links.new(p_tr.outputs["BSDF"], p_mx.inputs[2])
        pnt.links.new(p_mx.outputs["Shader"], p_out.inputs["Surface"])

        bpy.context.view_layer.update()
        inv_scr = screen_anchor.matrix_world.inverted()
        hx_ap = yt_w * 0.486
        hz_ap = scr_h_real * 0.478
        n_ap_polys = 0
        for o in new_mbp_objs:
            if o.type != 'MESH' or not o.data or len(o.data.polygons) == 0:
                continue
            mw_to_scr = inv_scr @ o.matrix_world
            hit_idxs = []
            for poly in o.data.polygons:
                c_s = mw_to_scr @ poly.center
                # Any vertex OR center inside aperture -> ZERO diagonal opaque slivers slicing across portal!
                in_ap = (abs(c_s.x) < hx_ap and abs(c_s.z) < hz_ap and -0.25 < c_s.y < 0.75)
                if not in_ap:
                    for vi in poly.vertices:
                        v_s = mw_to_scr @ o.data.vertices[vi].co
                        if abs(v_s.x) < hx_ap and abs(v_s.z) < hz_ap and -0.25 < v_s.y < 0.75:
                            in_ap = True
                            break
                if in_ap:
                    hit_idxs.append(poly.index)
            if hit_idxs:
                slot_p = len(o.data.materials)
                o.data.materials.append(mat_portal_ap)
                for pidx in hit_idxs:
                    o.data.polygons[pidx].material_index = slot_p
                o.data.update()
                n_ap_polys += len(hit_idxs)
        print(f"[MBP_PORTAL] Converted {n_ap_polys} interior screen/lid-back/Apple-logo polygons into transparent portal aperture (bezel stays 100% solid!)", flush=True)

        # Light-tight back shutter behind aperture while portal_open_val == 0
        bm_sh = bmesh.new(); bmesh.ops.create_grid(bm_sh, x_segments=1, y_segments=1, size=0.5)
        m_sh = bpy.data.meshes.new("YTPortalShutterM"); bm_sh.to_mesh(m_sh); bm_sh.free()
        portal_shutter = bpy.data.objects.new("YTPortalBackShutter", m_sh)
        portal_shutter.location = (0.0, wall_y - 0.02, 0.03)
        portal_shutter.rotation_euler = (math.pi * 0.5, 0.0, 0.0)
        portal_shutter.scale = (5.40, 3.50, 1.0)
        portal_shutter.data.materials.append(mat_portal_ap)
        portal_shutter.visible_shadow = False
        link_obj(portal_shutter, col); portal_shutter.parent = parent

    # Sleek Soft-Matte Apple Magic Mouse (ZERO glossy glare!)
    mat_mb_body = make_pbr_mat("MBPMouseAlum", (0.16, 0.17, 0.20, 1.0), metallic=0.72, roughness=0.40, coat=0.0, spec=0.28)
    bm_ms = bmesh.new()
    bmesh.ops.create_uvsphere(bm_ms, u_segments=36, v_segments=20, radius=1.0)
    for v in bm_ms.verts:
        v.co.x *= 0.29; v.co.y *= 0.58; v.co.z = max(0.0, v.co.z) * 0.135
    m_ms = bpy.data.meshes.new("MagicMouseTopM"); bm_ms.to_mesh(m_ms); bm_ms.free(); set_smooth(m_ms)
    o_ms = bpy.data.objects.new("MagicMouse", m_ms)
    o_ms.location = (3.92, -3.05, z_desk + 0.036)
    o_ms.rotation_euler = (0.0, 0.0, math.radians(-10.0))
    o_ms.data.materials.append(make_pbr_mat("MagicMouseGlass", (0.042, 0.046, 0.058, 1.0), metallic=0.06, roughness=0.38, coat=0.0, spec=0.22))
    ss_ms = o_ms.modifiers.new("SmoothSub", 'SUBSURF'); ss_ms.levels = 2; ss_ms.render_levels = 2
    link_obj(o_ms, col); o_ms.parent = parent
    rounded_slab("MagicMouseBase", (3.92, -3.05, z_desk + 0.029), 0.52, 1.06, 0.016, 0.24, mat_mb_body, prt=parent, segs=6)

    # 4. CURATED TOKYO DESK PROPS - ARCHITECT LAMP VISIBLY TURNED ON WITH WARM GLOWING INNER SHADE CAVITY!
    lamp_o = import_cc0_model("YTDeskLamp", os.path.join(mod_dir, "desk_lamp_arm_01"), col, parent=parent,
                              location=(-4.75, -1.15, z_desk), rotation=(0.0, 0.0, math.radians(-135.0)), scale=4.15)
    b_cw = Vector((-4.19, -1.78, z_desk + 3.24))
    open_dir = Vector((0.51, -0.21, -0.83)).normalized()
    if lamp_o:
        mat_lamp_doff = make_pbr_mat("YTLampDoffSteel", (0.055, 0.060, 0.072, 1.0), metallic=0.55, roughness=0.52, coat=0.0)
        mat_lamp_bulb = make_pbr_mat("YTLampWarmBulb",  (1.0, 0.88, 0.66, 1.0), 0.0, 0.3, 0.0,
                                     emission=(1.0, 0.84, 0.60, 1.0), emission_str=16.0)
        mat_lamp_inner = make_pbr_mat("YTLampInnerEnamel", (1.0, 0.90, 0.72, 1.0), metallic=0.0, roughness=0.58, coat=0.0,
                                      emission=(1.0, 0.78, 0.48, 1.0), emission_str=5.2)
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
        # Collect ALL raycast-verified inner-shade cavity indices BEFORE materials.append() (avoids Blender 4.5 iterator truncation!)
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
                print(f"[LAMP_V13E] inner_enamel_faces={len(inner_poly_idxs)}, open_dir={tuple(round(x,3) for x in open_dir)}", flush=True)
    import_cc0_model("YTDeskNotebook", os.path.join(mod_dir, "binder_notebook"), col, parent=parent,
                     location=(-4.85, -3.80, z_desk), rotation=(0.0, 0.0, math.radians(24.0)), scale=3.65)
    import_cc0_model("YTDeskCassette", os.path.join(mod_dir, "cassette_player"), col, parent=parent,
                     location=(-3.95, -2.55, z_desk), rotation=(0.0, 0.0, math.radians(38.0)), scale=3.80)
    import_cc0_model("YTDeskPlant", os.path.join(mod_dir, "potted_plant_04"), col, parent=parent,
                     location=(5.40, -0.55, z_desk), rotation=(0.0, 0.0, math.radians(-22.0)), scale=4.85)
    import_cc0_model("YTDeskClock", os.path.join(mod_dir, "alarm_clock_01"), col, parent=parent,
                     location=(4.25, -0.85, z_desk), rotation=(0.0, 0.0, math.radians(-28.0)), scale=4.35)
    import_cc0_model("YTDeskCam", os.path.join(mod_dir, "Camera_01"), col, parent=parent,
                     location=(5.05, -3.70, z_desk), rotation=(0.0, 0.0, math.radians(-32.0)), scale=4.05)

    # 5. ALL-SOFT VELVETY COZY DESK LIGHTING (ZERO GLOWING BEZEL RIM, ZERO SHINY GLARE!)
    def add_yt_light(nm, loc, rot, sx, sy, energy, rgb):
        ld = bpy.data.lights.new(nm, type='AREA')
        ld.shape = 'RECTANGLE'; ld.size = sx; ld.size_y = sy
        ld.energy = energy; ld.color = rgb
        lo = bpy.data.objects.new(nm, ld)
        lo.location = loc; lo.rotation_euler = rot
        link_obj(lo, col); lo.parent = parent
        return lo

    # 1. Ultra-soft wide low-glare chassis fill exclusively for MacBook matte body (forward-positioned -> ZERO white lid rim halo!)
    ch_top = add_yt_light("YTChassisSoftTop", ( 0.0, -5.60, 2.55), (math.radians( 42.0), 0.0, 0.0), 9.5, 4.80, 125.0, (0.94, 0.94, 0.98))
    ch_rim = add_yt_light("YTChassisRimL",    (-4.6, -5.00, 1.95), (math.radians( 52.0), math.radians(-28.0), math.radians(-20.0)), 4.6, 3.00, 130.0, (1.0, 0.88, 0.74))
    ch_r   = add_yt_light("YTChassisRimR",    ( 5.0, -4.80, 1.85), (math.radians( 50.0), math.radians( 26.0), math.radians( 18.0)), 4.6, 3.00,  62.0, (0.78, 0.88, 1.0))
    for _cl in (ch_top, ch_rim, ch_r):
        _cl.light_linking.receiver_collection = mbp_body_col
        _cl.visible_camera = False

    # 2. Ultra-Soft Diffused Warm Desk Lamp Pool + Cozy Inner Cavity Glow aligned strictly to physical cone axis!
    ld_spot = bpy.data.lights.new("YTDeskLampSpot", type='SPOT')
    ld_spot.energy = 420.0; ld_spot.shadow_soft_size = 0.62; ld_spot.color = (1.0, 0.80, 0.54)
    ld_spot.spot_size = math.radians(90.0); ld_spot.spot_blend = 0.88
    lo_spot = bpy.data.objects.new("YTDeskLampSpot", ld_spot)
    lo_spot.location = b_cw + open_dir * 0.36
    lo_spot.rotation_euler = open_dir.to_track_quat('-Z', 'Y').to_euler()
    lo_spot.visible_glossy = False
    link_obj(lo_spot, col); lo_spot.parent = parent

    ld_bpt = bpy.data.lights.new("YTLampSoftHalo", type='POINT')
    ld_bpt.energy = 95.0; ld_bpt.shadow_soft_size = 0.28; ld_bpt.color = (1.0, 0.80, 0.54)
    lo_bpt = bpy.data.objects.new("YTLampSoftHalo", ld_bpt)
    lo_bpt.location = b_cw + open_dir * 0.28
    lo_bpt.visible_glossy = False
    link_obj(lo_bpt, col); lo_bpt.parent = parent

    # 3. Balanced Soft Desk & Fluted Wall Fill (100% visible_glossy=False -> velvety soft matte studio!)
    desk_k = add_yt_light("YTDeskKeyL",   (-5.2, -5.80, 2.45), (math.radians(46.0), math.radians(-24.0), math.radians(-24.0)), 4.8, 3.2, 165.0, (1.0, 0.88, 0.74))
    desk_r = add_yt_light("YTDeskFillR",  ( 5.4, -5.20, 2.15), (math.radians(42.0), math.radians( 22.0), math.radians( 28.0)), 4.6, 3.0, 140.0, (0.76, 0.88, 1.0))
    wall_y_light = 1.15 if portal_mode else 2.40
    wall_l = add_yt_light("YTWallWashL",  (-3.8, wall_y_light, 1.45), (math.radians(-86.0), 0.0, math.radians( 18.0)), 5.4, 3.4, 285.0, (1.0, 0.76, 0.64))
    wall_r = add_yt_light("YTWallWashR",  ( 3.8, wall_y_light, 1.45), (math.radians(-86.0), 0.0, math.radians(-18.0)), 5.4, 3.4, 250.0, (0.50, 0.76, 1.0))
    for _sl in (desk_k, desk_r, wall_l, wall_r):
        _sl.visible_glossy = False
        _sl.visible_camera = False

    studio_lights = [
        (lo_obj.data, float(lo_obj.data.energy))
        for lo_obj in (ch_top, ch_rim, ch_r, lo_spot, lo_bpt, desk_k, desk_r, wall_l, wall_r)
    ]
    yt_studio_col = None
    if portal_mode:
        # Cycles Light-Linking isolation: 0% MacBook studio light can EVER leak through portal into Kamar 1K!
        yt_studio_col = bpy.data.collections.new("YTStudioOnlyCol")
        bpy.context.scene.collection.children.link(yt_studio_col)
        for _so_m in parent.children_recursive:
            if _so_m.type == 'MESH' and _so_m.name not in yt_studio_col.objects:
                yt_studio_col.objects.link(_so_m)
        for _st_l in (lo_spot, lo_bpt, desk_k, desk_r, wall_l, wall_r):
            _st_l.light_linking.receiver_collection = yt_studio_col

    return {
        "laptop_root": laptop_root,
        "screen_anchor": screen_anchor,
        "screen_w": yt_w - 0.02,
        "screen_h": scr_h_real - 0.02,
        "portal_open_val": portal_open_val,
        "portal_shutter": portal_shutter,
        "portal_rear_wall_objs": portal_rear_wall_objs,
        "studio_lights": studio_lights,
        "studio_col": yt_studio_col,
    }

# ---------------------------------------------------------------------------
# ZONE 1: V13 STYLIZED CYCLES ANIME-MV 1K BEDROOM (OFFICIAL MV 00:32-02:04!)
# Authentic Yoru ni Kakeru DNA: 45-deg Diagonal Sakura-Pink (#F48EA7) vs Slate-Teal (#558E9B)
# color-blocked matte plaster & pale birch floor, sculpted arched-slat bed + rumpled duvet,
# twin 3-drawer nightstands + glowing flared-shade bedside lamp, lathed round pedestal table
# with frosted bud vase & single white cosmos flower + pedestal stool, Japanese paneled door,
# and grounded 65" Modern OLED TV! (ZERO western grandma sofa, ZERO bowling alley, ZERO glossy floor!)
# ---------------------------------------------------------------------------
def build_hyperreal_apartment(col, cc0_dir, tex_assets_dir=None, y_start=9.0, length=17.0, width=7.4, height=3.85):
    root = bpy.data.objects.new("Zone1_HyperApt_Root", None)
    link_obj(root, col)
    y_mid = y_start + length * 0.5
    z_fl = -1.65

    tex_dir = os.path.join(cc0_dir, "textures")
    mod_dir = os.path.join(cc0_dir, "models")

    # Signature Yoru ni Kakeru Official MV 45-deg Diagonal Light-Shaft Shader (Velvet Matte Pastel + Real 2K Diffuse/Normal Grain!)
    def make_mv_diagonal_mat(name, col_shadow, col_sun, tex_sub="painted_plaster_wall",
                             scale=0.42, normal_str=0.65, rough_val=0.92, split_offset=8.6, feather=0.55,
                             diff_blend=0.22):
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        nt = mat.node_tree
        bsdf = nt.nodes["Principled BSDF"]
        bsdf.inputs["Metallic"].default_value = 0.0
        bsdf.inputs["Roughness"].default_value = rough_val
        bsdf.inputs["Specular IOR Level"].default_value = 0.14
        if "Coat Weight" in bsdf.inputs: bsdf.inputs["Coat Weight"].default_value = 0.0

        geom = nt.nodes.new("ShaderNodeNewGeometry")
        dot  = nt.nodes.new("ShaderNodeVectorMath"); dot.operation = 'DOT_PRODUCT'
        dot.inputs[1].default_value = (0.48, 0.42, 0.72)  # Crisp iconic 45-deg MV diagonal light plane!
        mr   = nt.nodes.new("ShaderNodeMapRange"); mr.clamp = True
        mr.inputs["From Min"].default_value = split_offset - feather
        mr.inputs["From Max"].default_value = split_offset + feather
        mx   = nt.nodes.new("ShaderNodeMix"); mx.data_type = 'RGBA'
        mx.inputs[6].default_value = col_sun      # Warm Dusty Sakura-Pink plane (#F48EA7)
        mx.inputs[7].default_value = col_shadow   # Muted Slate-Teal plane (#558E9B)
        nt.links.new(geom.outputs["Position"], dot.inputs[0])
        nt.links.new(dot.outputs["Value"], mr.inputs["Value"])
        nt.links.new(mr.outputs["Result"], mx.inputs[0])

        tc = nt.nodes.new("ShaderNodeTexCoord")
        mp = nt.nodes.new("ShaderNodeMapping"); mp.inputs["Scale"].default_value = (scale, scale, scale)
        nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])

        # Blend real 2K wood-plank / plaster diffuse grain softly so matte pastel surfaces NEVER read as flat plastic!
        dif_p = os.path.join(tex_dir, tex_sub, "Diffuse.jpg")
        if diff_blend > 0.01 and os.path.exists(dif_p):
            td = nt.nodes.new("ShaderNodeTexImage"); td.projection = 'BOX'; td.projection_blend = 0.2
            imd = bpy.data.images.load(dif_p, check_existing=True); imd.colorspace_settings.name = 'sRGB'
            td.image = imd
            nt.links.new(mp.outputs["Vector"], td.inputs["Vector"])
            bw = nt.nodes.new("ShaderNodeRGBToBW")
            nt.links.new(td.outputs["Color"], bw.inputs["Color"])
            lr_g = nt.nodes.new("ShaderNodeMapRange"); lr_g.clamp = True
            lr_g.inputs["From Min"].default_value = 0.0; lr_g.inputs["From Max"].default_value = 1.0
            lr_g.inputs["To Min"].default_value = 1.0 - diff_blend; lr_g.inputs["To Max"].default_value = 1.0 + diff_blend * 0.45
            nt.links.new(bw.outputs["Val"], lr_g.inputs["Value"])
            mx_d = nt.nodes.new("ShaderNodeMix"); mx_d.data_type = 'RGBA'; mx_d.blend_type = 'MULTIPLY'
            mx_d.inputs[0].default_value = 1.0
            nt.links.new(mx.outputs[2], mx_d.inputs[6])
            nt.links.new(lr_g.outputs["Result"], mx_d.inputs[7])
            nt.links.new(mx_d.outputs[2], bsdf.inputs["Base Color"])
        else:
            nt.links.new(mx.outputs[2], bsdf.inputs["Base Color"])

        nor_p = os.path.join(tex_dir, tex_sub, "nor_gl.jpg")
        if os.path.exists(nor_p):
            tn = nt.nodes.new("ShaderNodeTexImage"); tn.projection = 'BOX'; tn.projection_blend = 0.2
            img = bpy.data.images.load(nor_p, check_existing=True); img.colorspace_settings.name = 'Non-Color'
            tn.image = img
            nrm = nt.nodes.new("ShaderNodeNormalMap"); nrm.inputs["Strength"].default_value = normal_str
            nt.links.new(mp.outputs["Vector"], tn.inputs["Vector"])
            nt.links.new(tn.outputs["Color"], nrm.inputs["Color"])
            nt.links.new(nrm.outputs["Normal"], bsdf.inputs["Normal"])
        return mat

    # Official MV Matte Pastel Surfaces with Subtle Real Japanese Wood-Plank & Plaster Micro-Grain (ZERO flat plastic!)
    mat_floor = make_mv_diagonal_mat(
        "AptMVMatteBirchFloor",
        col_shadow=(0.24, 0.34, 0.42, 1.0), col_sun=(0.64, 0.44, 0.48, 1.0),
        tex_sub="plank_flooring_02", scale=0.52, normal_str=0.90, rough_val=0.86, split_offset=6.8, feather=0.65,
        diff_blend=0.38
    )
    mat_wall_l = make_mv_diagonal_mat(
        "AptMVWallDiagL",
        col_shadow=(0.18, 0.36, 0.44, 1.0), col_sun=(0.74, 0.38, 0.48, 1.0),
        tex_sub="painted_plaster_wall", scale=0.40, normal_str=0.72, rough_val=0.92, split_offset=6.2, feather=0.45,
        diff_blend=0.20
    )
    mat_wall_r = make_mv_diagonal_mat(
        "AptMVWallDiagR",
        col_shadow=(0.24, 0.38, 0.46, 1.0), col_sun=(0.80, 0.44, 0.54, 1.0),
        tex_sub="painted_plaster_wall", scale=0.40, normal_str=0.72, rough_val=0.92, split_offset=9.2, feather=0.45,
        diff_blend=0.20
    )
    mat_ceil      = make_pbr_mat("AptMVMatteCeil",  (0.18, 0.24, 0.32, 1.0), metallic=0.0, roughness=0.95, coat=0.0, spec=0.08)
    mat_ink_trim  = make_pbr_mat("AptMVInkTrim",    (0.06, 0.09, 0.14, 1.0), metallic=0.12, roughness=0.55, coat=0.0)
    mat_wainscot  = make_pbr_mat("AptMVWainscot",   (0.86, 0.72, 0.76, 1.0), metallic=0.0, roughness=0.84, coat=0.0)
    mat_alum      = make_pbr_mat("AptNavyAlum",     (0.06, 0.09, 0.14, 1.0), metallic=0.72, roughness=0.36, coat=0.0)
    mat_neon_pink = make_pbr_mat("AptNeonSakura",   (1.0, 0.58, 0.74, 1.0), 0.0, 0.2, 0.0, emission=(1.0, 0.50, 0.68, 1.0), emission_str=3.2)
    mat_rug       = make_woven_rug_mat("AptWovenRug")

    # High-Craft Sculpted Bed, Nightstands, Pedestal Table, Cosmos Flower & Door Materials (100% Velvet Matte / Satin!)
    mat_bed_wood  = make_pbr_mat("MVBedBlushWalnut", (0.28, 0.17, 0.16, 1.0), metallic=0.0, roughness=0.62, coat=0.0, spec=0.22)
    mat_duvet     = make_pbr_mat("MVDuvetSakura",    (0.88, 0.56, 0.64, 1.0), metallic=0.0, roughness=0.92, coat=0.0, spec=0.08)
    mat_sheet     = make_pbr_mat("MVSheetCream",     (0.95, 0.88, 0.89, 1.0), metallic=0.0, roughness=0.90, coat=0.0, spec=0.08)
    mat_pil_teal  = make_pbr_mat("MVPillowTeal",     (0.32, 0.58, 0.64, 1.0), metallic=0.0, roughness=0.90, coat=0.0, spec=0.08)
    mat_pil_rose  = make_pbr_mat("MVPillowRose",     (0.92, 0.66, 0.72, 1.0), metallic=0.0, roughness=0.90, coat=0.0, spec=0.08)
    mat_nightstd  = make_pbr_mat("MVNightstandClay", (0.86, 0.68, 0.72, 1.0), metallic=0.0, roughness=0.72, coat=0.0, spec=0.18)
    mat_brass     = make_pbr_mat("MVKnobBrass",      (0.82, 0.68, 0.44, 1.0), metallic=0.85, roughness=0.34, coat=0.0)
    mat_pedestal  = make_pbr_mat("MVPedestalCream",  (0.92, 0.80, 0.82, 1.0), metallic=0.0, roughness=0.64, coat=0.0, spec=0.20)
    mat_door_teal = make_pbr_mat("MVDoorSlateTeal",  (0.24, 0.46, 0.52, 1.0), metallic=0.0, roughness=0.74, coat=0.0, spec=0.16)
    mat_vase_gl   = make_pbr_mat("MVBudVaseFrosted", (0.78, 0.90, 0.92, 1.0), metallic=0.0, roughness=0.28, coat=0.18, spec=0.45)
    mat_stem      = make_pbr_mat("MVCosmosStem",     (0.18, 0.36, 0.28, 1.0), metallic=0.0, roughness=0.68, coat=0.0)
    mat_petal     = make_pbr_mat("MVCosmosPetal",    (0.98, 0.94, 0.96, 1.0), metallic=0.0, roughness=0.72, coat=0.0, emission=(0.98, 0.88, 0.92, 1.0), emission_str=0.28)
    mat_pollen    = make_pbr_mat("MVCosmosCenter",   (0.96, 0.74, 0.28, 1.0), metallic=0.0, roughness=0.65, coat=0.0, emission=(0.98, 0.74, 0.26, 1.0), emission_str=0.35)
    mat_lamp_shd  = make_pbr_mat("MVBedLampShade",   (0.98, 0.88, 0.82, 1.0), metallic=0.0, roughness=0.85, coat=0.0, emission=(1.0, 0.78, 0.64, 1.0), emission_str=2.85)

    # Moody Deep Midnight-Slate Japanese Linen Curtains (ZERO white-on-white behind balcony lyrics!)
    mat_curtain = bpy.data.materials.new("AptRealLinenCurtain")
    mat_curtain.use_nodes = True
    cnt = mat_curtain.node_tree; cnt.nodes.clear()
    c_out = cnt.nodes.new("ShaderNodeOutputMaterial")
    c_bsdf = cnt.nodes.new("ShaderNodeBsdfPrincipled")
    c_bsdf.inputs["Base Color"].default_value = (0.11, 0.15, 0.24, 1.0)
    c_bsdf.inputs["Roughness"].default_value = 0.92
    c_bsdf.inputs["Sheen Weight"].default_value = 0.65
    c_tr = cnt.nodes.new("ShaderNodeBsdfTranslucent")
    c_tr.inputs["Color"].default_value = (0.18, 0.26, 0.42, 1.0)
    c_mx = cnt.nodes.new("ShaderNodeMixShader")
    c_mx.inputs["Fac"].default_value = 0.22
    cnt.links.new(c_bsdf.outputs["BSDF"], c_mx.inputs[1])
    cnt.links.new(c_tr.outputs["BSDF"], c_mx.inputs[2])
    cnt.links.new(c_mx.outputs["Shader"], c_out.inputs["Surface"])

    def box(name, loc, scale, mat, bev_w=0.0, rot=(0, 0, 0), prt=root):
        bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1.0)
        for v in bm.verts:
            v.co.x *= scale[0]; v.co.y *= scale[1]; v.co.z *= scale[2]
        m = bpy.data.meshes.new(name); bm.to_mesh(m); bm.free()
        o = bpy.data.objects.new(name, m); o.location = loc; o.rotation_euler = rot; o.data.materials.append(mat)
        if bev_w > 0.0:
            bv = o.modifiers.new("Bev", 'BEVEL'); bv.width = bev_w; bv.segments = 2
            set_smooth(m)
        link_obj(o, col); o.parent = prt
        return o

    def lathe_mesh(name, profile_rz, loc, mat, segs=40, prt=root):
        """High-craft spun 3D lathe mesh from (radius, z) profile points (pedestal table, stool, lamp base, vase!)."""
        bm = bmesh.new()
        rings = []
        for r, z in profile_rz:
            ring = []
            for s in range(segs):
                a = 2.0 * math.pi * s / segs
                ring.append(bm.verts.new((r * math.cos(a), r * math.sin(a), z)))
            rings.append(ring)
        for ri in range(len(rings) - 1):
            for s in range(segs):
                sn = (s + 1) % segs
                bm.faces.new((rings[ri][s], rings[ri][sn], rings[ri+1][sn], rings[ri+1][s]))
        if profile_rz[0][0] > 0.002:
            bm.faces.new(rings[0][::-1])
        if profile_rz[-1][0] > 0.002:
            bm.faces.new(rings[-1])
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        m = bpy.data.meshes.new(name + "M"); bm.to_mesh(m); bm.free(); set_smooth(m)
        o = bpy.data.objects.new(name, m); o.location = loc; o.data.materials.append(mat)
        link_obj(o, col); o.parent = prt
        return o

    # 1. COZY PROPORTIONATE JAPANESE 1K ROOM SHELL + WAINSCOTING BAND + SOFT COVE NEON
    # Non-coplanar interior-trimmed floor/ceiling/backwall vs outer side walls -> ZERO diagonal Z-fighting triangles at Y=8.60!
    box("AptFloor",    (0.0, y_mid, z_fl - 0.12),              (width - 0.304, length + 0.74, 0.24), mat_floor)
    box("AptCeiling",  (0.0, y_mid, z_fl + height),            (width - 0.304, length + 0.74, 0.24), mat_ceil)
    box("AptWallL",    (-width*0.5, y_mid, z_fl + height*0.5 + 0.02), (0.3, length + 0.8, height + 0.56), mat_wall_l)
    box("AptWallR",    ( width*0.5, y_mid, z_fl + height*0.5 + 0.02), (0.3, length + 0.8, height + 0.56), mat_wall_r)
    box("AptBackWall", (0.0, y_start - 0.20, z_fl + height*0.5 - 0.06), (width - 0.308, 0.28, height - 0.124), mat_wall_l)
    # Crisp thin dark-ink Japanese baseboard & horizontal wainscoting chair-rail (Official MV 01:52-02:04 detail!)
    box("AptBaseL",    (-width*0.5 + 0.165, y_mid, z_fl + 0.055), (0.03, length, 0.11), mat_ink_trim)
    box("AptBaseR",    ( width*0.5 - 0.165, y_mid, z_fl + 0.055), (0.03, length, 0.11), mat_ink_trim)
    box("AptWainR",    ( width*0.5 - 0.165, y_mid, z_fl + 1.08),  (0.028, length - 0.6, 0.045), mat_wainscot, bev_w=0.006)
    box("AptWainL",    (-width*0.5 + 0.165, y_mid, z_fl + 1.08),  (0.028, length - 0.6, 0.045), mat_wainscot, bev_w=0.006)
    box("AptCoveNeonL", (-width*0.5 + 0.18, y_mid + 0.5, z_fl + height - 0.18), (0.025, length - 2.2, 0.028), mat_neon_pink)
    box("AptCoveNeonR", ( width*0.5 - 0.18, y_mid + 0.5, z_fl + height - 0.18), (0.025, length - 2.2, 0.028), mat_neon_pink)
    # Symmetrical recessed blush-plaster ceiling beams (5.6m / 5.8m / 5.6m thirds; zero dark-navy top-edge clip during 3.35-3.65s portal entry!)
    for by in (y_start + 5.6, y_start + 11.4):
        box(f"CeilBeam_{by}", (0.0, by, z_fl + height - 0.135), (width - 0.22, 0.16, 0.09), mat_wainscot, bev_w=0.008)

    # 2. ICONIC PANELED JAPANESE INTERIOR DOOR ON LEFT WALL (Official MV 00:32-00:48!)
    dx_w = -width * 0.5 + 0.165
    dy_d = y_start + 3.4
    box("MVDoorFrame",   (dx_w, dy_d, z_fl + 1.06), (0.06, 1.02, 2.12), mat_ink_trim, bev_w=0.008)
    box("MVDoorLeaf",    (dx_w + 0.02, dy_d, z_fl + 1.04), (0.04, 0.90, 2.06), mat_door_teal, bev_w=0.006)
    box("MVDoorPanelUp", (dx_w + 0.042, dy_d, z_fl + 1.44), (0.018, 0.64, 0.88), mat_wainscot, bev_w=0.005)
    box("MVDoorPanelDn", (dx_w + 0.042, dy_d, z_fl + 0.54), (0.018, 0.64, 0.68), mat_wainscot, bev_w=0.005)
    box("MVDoorPlate",   (dx_w + 0.050, dy_d + 0.34, z_fl + 0.98), (0.015, 0.055, 0.20), mat_brass, bev_w=0.004)
    box("MVDoorHandle",  (dx_w + 0.095, dy_d + 0.29, z_fl + 1.01), (0.035, 0.13, 0.026), mat_brass, bev_w=0.005)

    # 3. GROUNDED CREDENZA ON LEFT WALL (Y = 16.80, dead-center opposite the Sculpted MV Bed!) + Real CC0 Media Props
    cab_sc = 1.05
    cab_top = z_fl + 0.680 * cab_sc
    import_cc0_model("RealMVCabinet", os.path.join(mod_dir, "modern_wooden_cabinet"), col, parent=root,
                     location=(-width*0.5 + 0.48, y_start + 7.80, z_fl),
                     rotation=(0.0, 0.0, math.radians(90.0)), scale=cab_sc)
    import_cc0_model("CabBoombox", os.path.join(mod_dir, "boombox"), col, parent=root,
                     location=(-width*0.5 + 0.63, y_start + 6.73, cab_top),
                     rotation=(0.0, 0.0, math.radians(78.0)), scale=0.66)
    import_cc0_model("CabCeramicVase", os.path.join(mod_dir, "ceramic_vase_01"), col, parent=root,
                     location=(-width*0.5 + 0.62, y_start + 8.85, cab_top),
                     rotation=(0.0, 0.0, math.radians(20.0)), scale=0.80)
    import_cc0_model("CabVintageCam", os.path.join(mod_dir, "Camera_01"), col, parent=root,
                     location=(-width*0.5 + 0.60, y_start + 7.12, cab_top),
                     rotation=(0.0, 0.0, math.radians(102.0)), scale=1.00)

    # Curated Official MV Sideboard Console + Slender Bud Vases + Framed Rising-Sun Art north of TV (ZERO half-empty metal shelf!)
    sb_x = -width * 0.5 + 0.44
    sb_y = y_start + 11.45
    box("MVSideboardBody", (sb_x, sb_y, z_fl + 0.44), (0.46, 1.75, 0.72), mat_nightstd, bev_w=0.012)
    for lx in (-0.18, 0.18):
        for ly in (-0.78, 0.78):
            lathe_mesh(f"MVSBLeg_{lx:.1f}_{ly:.1f}", [(0.016, 0.0), (0.022, 0.09)], (sb_x + lx, sb_y + ly, z_fl), mat_bed_wood, segs=12)
    box("MVSideboardTop", (sb_x, sb_y, z_fl + 0.81), (0.50, 1.80, 0.032), mat_pedestal, bev_w=0.008)
    sb_top = z_fl + 0.826
    lathe_mesh("MVSideVaseA", [(0.045, 0.0), (0.068, 0.09), (0.052, 0.19), (0.024, 0.30), (0.030, 0.34)],
               (sb_x + 0.02, sb_y - 0.48, sb_top), mat_vase_gl, segs=28)
    lathe_mesh("MVSideVaseB", [(0.038, 0.0), (0.056, 0.07), (0.042, 0.15), (0.020, 0.22), (0.025, 0.25)],
               (sb_x + 0.04, sb_y - 0.28, sb_top), mat_pedestal, segs=28)
    import_cc0_model("SideboardBooks", os.path.join(mod_dir, "book_encyclopedia_set_01"), col, parent=root,
                     location=(sb_x + 0.02, sb_y + 0.35, sb_top),
                     rotation=(0.0, 0.0, math.radians(90.0)), scale=1.05)
    if tex_assets_dir:
        fp_mv_art = os.path.join(tex_assets_dir, "mv_clips", "poster_0_title.jpg")
        if os.path.exists(fp_mv_art):
            art_l = build_oled_frame(
                "AptMVArtFrameL", col, w=1.42, h=0.80, depth=0.028, radius=0.012, bezel_pad=0.032,
                image_path=fp_mv_art, bezel_color=(0.06, 0.09, 0.14, 1.0), bezel_rough=0.40, bezel_metal=0.45,
                emission_strength=0.38
            )
            art_l["root"].location = (-width * 0.5 + 0.20, sb_y, 0.72)
            art_l["root"].rotation_euler = (0.0, 0.0, math.radians(90.0))
            art_l["root"].parent = root

    # 4. HIGH-CRAFT SCULPTED OFFICIAL MV MINIMAL JAPANESE BED (01:52-02:04: Arched Vertical-Slat Headboard + Rumpled Duvet!)
    bed_x = width * 0.5 - 1.38   # Foot extends neatly to X ~ +1.25, headboard flush near right wall X = +3.52!
    bed_y = y_start + 7.80       # Y = 16.80 -> centered symmetrically opposite the 65" OLED MV TV!
    bed_w = 2.08                 # Width along Y
    bed_l = 2.20                 # Length along X
    # Subtle low-profile woven Japanese bedside rug tucked strictly beneath bed & nightstands (ZERO stray corner in TV view!)
    box("AptRug", (bed_x + 0.08, bed_y, z_fl + 0.004), (2.45, 3.65, 0.008), mat_rug, bev_w=0.003)
    # Beveled solid timber bed platform frame + 4 tapered cylindrical wooden legs
    box("MVBedFrame", (bed_x, bed_y, z_fl + 0.25), (bed_l, bed_w, 0.16), mat_bed_wood, bev_w=0.014)
    for lx in (-bed_l*0.44, bed_l*0.44):
        for ly in (-bed_w*0.44, bed_w*0.44):
            lathe_mesh(f"MVBedLeg_{lx:.1f}_{ly:.1f}", [(0.024, 0.0), (0.036, 0.18)],
                       (bed_x + lx, bed_y + ly, z_fl), mat_bed_wood, segs=16)
    # Iconic Arched Vertical-Slat Headboard (01:52-02:04!): Curved top wooden arch + 13 crisp vertical spindles!
    hb_x = bed_x + bed_l * 0.5 - 0.05
    box("MVHeadPostL", (hb_x, bed_y - bed_w*0.48, z_fl + 0.66), (0.075, 0.075, 1.02), mat_bed_wood, bev_w=0.010)
    box("MVHeadPostR", (hb_x, bed_y + bed_w*0.48, z_fl + 0.66), (0.075, 0.075, 1.02), mat_bed_wood, bev_w=0.010)
    box("MVHeadBotRail", (hb_x, bed_y, z_fl + 0.34), (0.055, bed_w * 0.94, 0.065), mat_bed_wood, bev_w=0.008)
    # Smooth arched top headboard beam (24-segment curved sweep!)
    bm_arch = bmesh.new()
    arch_segs = 24
    arch_rings = []
    for ai in range(arch_segs + 1):
        ua = ai / arch_segs
        ay = lerp(-bed_w * 0.49, bed_w * 0.49, ua)
        az = z_fl + 1.14 + 0.22 * math.sin(math.pi * ua)
        hw_x, hw_z = 0.034, 0.038
        arch_rings.append([
            bm_arch.verts.new((hb_x - hw_x, bed_y + ay, az - hw_z)),
            bm_arch.verts.new((hb_x + hw_x, bed_y + ay, az - hw_z)),
            bm_arch.verts.new((hb_x + hw_x, bed_y + ay, az + hw_z)),
            bm_arch.verts.new((hb_x - hw_x, bed_y + ay, az + hw_z)),
        ])
    for ai in range(arch_segs):
        for k in range(4):
            kn = (k + 1) % 4
            bm_arch.faces.new((arch_rings[ai][k], arch_rings[ai][kn], arch_rings[ai+1][kn], arch_rings[ai+1][k]))
    bmesh.ops.recalc_face_normals(bm_arch, faces=bm_arch.faces)
    m_ar = bpy.data.meshes.new("MVHeadArchM"); bm_arch.to_mesh(m_ar); bm_arch.free(); set_smooth(m_ar)
    o_ar = bpy.data.objects.new("MVHeadArch", m_ar); o_ar.data.materials.append(mat_bed_wood)
    bv_ar = o_ar.modifiers.new("B", 'BEVEL'); bv_ar.width = 0.008; bv_ar.segments = 2
    link_obj(o_ar, col); o_ar.parent = root
    for si in range(13):
        us = (si + 1) / 14.0
        sy = lerp(-bed_w * 0.44, bed_w * 0.44, us)
        z_top_s = z_fl + 1.14 + 0.21 * math.sin(math.pi * us)
        h_s = z_top_s - (z_fl + 0.34)
        box(f"MVHeadSlat_{si}", (hb_x, bed_y + sy, z_fl + 0.34 + h_s * 0.5), (0.028, 0.042, h_s), mat_bed_wood, bev_w=0.005)
    # Softly Rounded Mattress + Organic Sculpted Subsurf Rumpled Sakura-Blush Duvet (NEVER a blocky cube!)
    o_mat = box("MVBedMattress", (bed_x - 0.02, bed_y, z_fl + 0.44), (bed_l - 0.14, bed_w - 0.12, 0.24), mat_sheet, bev_w=0.045)
    ss_m = o_mat.modifiers.new("SoftMat", 'SUBSURF'); ss_m.levels = 1; ss_m.render_levels = 2
    # Draped 32x32 cloth-sculpted sakura duvet covering lower 72% of mattress with organic rumpled folds & draped skirt!
    bm_dv = bmesh.new()
    nx_d, ny_d = 32, 32
    dv_verts = []
    dv_x0, dv_x1 = bed_x - bed_l * 0.50 - 0.08, bed_x + bed_l * 0.22
    dv_y0, dv_y1 = bed_y - bed_w * 0.50 - 0.10, bed_y + bed_w * 0.50 + 0.10
    for ix in range(nx_d + 1):
        ux = ix / nx_d
        px = lerp(dv_x0, dv_x1, ux)
        row = []
        for iy in range(ny_d + 1):
            uy = iy / ny_d
            py = lerp(dv_y0, dv_y1, uy)
            # Soft skirt drop over foot (-X) and left/right edges (±Y) + natural organic cloth folds!
            drop_y = max(0.0, abs(uy - 0.5) - 0.40) / 0.10
            drop_x = max(0.0, 0.09 - ux) / 0.09
            drop = min(1.0, math.hypot(drop_y, drop_x))
            fold = (
                0.026 * math.sin(ux * 9.5 + uy * 4.2)
                + 0.014 * math.cos(ux * 16.0 - uy * 11.5)
                + 0.010 * math.sin(uy * 19.0 + ux * 6.0)
            ) * (1.0 - 0.55 * drop)
            pz = (z_fl + 0.595) - 0.30 * (drop ** 1.65) + fold
            row.append(bm_dv.verts.new((px, py, pz)))
        dv_verts.append(row)
    for ix in range(nx_d):
        for iy in range(ny_d):
            bm_dv.faces.new((dv_verts[ix][iy], dv_verts[ix+1][iy], dv_verts[ix+1][iy+1], dv_verts[ix][iy+1]))
    bmesh.ops.recalc_face_normals(bm_dv, faces=bm_dv.faces)
    m_dv = bpy.data.meshes.new("MVBedDuvetM"); bm_dv.to_mesh(m_dv); bm_dv.free(); set_smooth(m_dv)
    o_dv = bpy.data.objects.new("MVBedDuvet", m_dv); o_dv.data.materials.append(mat_duvet)
    sol_d = o_dv.modifiers.new("DuvetThick", 'SOLIDIFY'); sol_d.thickness = 0.045; sol_d.offset = 0.0
    ss_d  = o_dv.modifiers.new("DuvetSmooth", 'SUBSURF'); ss_d.levels = 2; ss_d.render_levels = 2
    link_obj(o_dv, col); o_dv.parent = root
    # Twin Sculpted Fluffy Sleeping Pillows (Subsurf-puffed cushions resting cleanly against headboard!)
    for pi_idx, (py_off, p_mat, yaw_p) in enumerate(((-0.46, mat_sheet, 5.0), (0.46, mat_sheet, -6.0))):
        bm_p = bmesh.new(); bmesh.ops.create_cube(bm_p, size=1.0)
        bmesh.ops.subdivide_edges(bm_p, edges=bm_p.edges, cuts=4, use_grid_fill=True)
        for v in bm_p.verts:
            r2 = min(1.0, (v.co.x * 2.0) ** 2 + (v.co.y * 2.0) ** 2)
            puff = 0.65 + 0.55 * max(0.0, 1.0 - r2 * 0.72)
            v.co.x *= 0.46; v.co.y *= 0.74; v.co.z *= 0.18 * puff
        m_p = bpy.data.meshes.new(f"MVBedPillowM_{pi_idx}"); bm_p.to_mesh(m_p); bm_p.free(); set_smooth(m_p)
        o_p = bpy.data.objects.new(f"MVBedPillow_{pi_idx}", m_p)
        o_p.location = (hb_x - 0.34, bed_y + py_off, z_fl + 0.64)
        o_p.rotation_euler = (0.0, math.radians(-16.0), math.radians(yaw_p))
        o_p.data.materials.append(p_mat)
        ss_p = o_p.modifiers.new("Smooth", 'SUBSURF'); ss_p.levels = 2; ss_p.render_levels = 2
        link_obj(o_p, col); o_p.parent = root
    # Real CC0 Decorative Throw Pillows in MV Sakura-Rose & Muted Teal nestled cleanly in front!
    pil_hold = import_cc0_model("RealPillows", os.path.join(mod_dir, "throw_pillows_01"), col, parent=root,
                                location=(hb_x - 0.80, bed_y, z_fl + 0.60),
                                rotation=(0.0, 0.0, math.radians(-90.0)), scale=0.78)
    if pil_hold:
        p_c = 0
        for ch in pil_hold.children_recursive:
            if ch.type == 'MESH':
                for idx_m in range(len(ch.data.materials)):
                    ch.data.materials[idx_m] = mat_pil_rose if (p_c % 2 == 0) else mat_pil_teal
                    p_c += 1

    # 5. MATCHED PAIR OF OFFICIAL MV 3-DRAWER NIGHTSTANDS (01:52-02:04) + GLOWING BEDSIDE LAMP & PROPS!
    ns_x = width * 0.5 - 0.56
    ns_top = z_fl + 0.62
    for ns_i, ns_y in enumerate((bed_y - 1.48, bed_y + 1.48)):
        box(f"MVNightstandBody_{ns_i}", (ns_x, ns_y, z_fl + 0.35), (0.50, 0.58, 0.54), mat_nightstd, bev_w=0.012)
        for lx in (-0.20, 0.20):
            for ly in (-0.24, 0.24):
                lathe_mesh(f"MVNSLeg_{ns_i}_{lx:.1f}_{ly:.1f}", [(0.016, 0.0), (0.022, 0.09)],
                           (ns_x + lx, ns_y + ly, z_fl), mat_bed_wood, segs=12)
        for dr_i in range(3):
            dz = z_fl + 0.18 + dr_i * 0.165
            box(f"MVNSDrawer_{ns_i}_{dr_i}", (ns_x - 0.255, ns_y, dz), (0.022, 0.50, 0.135), mat_nightstd, bev_w=0.006)
            bm_kn = bmesh.new(); bmesh.ops.create_uvsphere(bm_kn, u_segments=14, v_segments=10, radius=0.017)
            m_kn = bpy.data.meshes.new(f"MVNSKnobM_{ns_i}_{dr_i}"); bm_kn.to_mesh(m_kn); bm_kn.free(); set_smooth(m_kn)
            o_kn = bpy.data.objects.new(f"MVNSKnob_{ns_i}_{dr_i}", m_kn)
            o_kn.location = (ns_x - 0.282, ns_y, dz)
            o_kn.data.materials.append(mat_brass)
            link_obj(o_kn, col); o_kn.parent = root
    # Classic Flared-Shade Glowing Bedside Table Lamp on South Nightstand (01:32-02:04!) + Real CC0 Alarm Clock
    lamp_nx, lamp_ny = ns_x - 0.02, bed_y - 1.54
    lathe_mesh("MVBedLampBase", [
        (0.095, 0.0), (0.105, 0.02), (0.068, 0.08), (0.082, 0.17), (0.042, 0.26), (0.024, 0.30)
    ], (lamp_nx, lamp_ny, ns_top), mat_pedestal, segs=32)
    o_bed_shd = lathe_mesh("MVBedLampShade", [
        (0.185, 0.24), (0.125, 0.48), (0.120, 0.48), (0.178, 0.24)
    ], (lamp_nx, lamp_ny, ns_top), mat_lamp_shd, segs=32)
    o_bed_shd.visible_shadow = False
    import_cc0_model("RealAlarmClock", os.path.join(mod_dir, "alarm_clock_01"), col, parent=root,
                     location=(ns_x - 0.12, bed_y - 1.30, ns_top),
                     rotation=(0.0, 0.0, math.radians(-118.0)), scale=1.05)
    # North Nightstand Props: Stacked Art Book + Potted Succulent + Sakura Glazed Mug
    import_cc0_model("TableNotebook", os.path.join(mod_dir, "binder_notebook"), col, parent=root,
                     location=(ns_x - 0.02, bed_y + 1.50, ns_top),
                     rotation=(0.0, 0.0, math.radians(12.0)), scale=0.68, pick_mesh_indices=[0])
    import_cc0_model("TableSucculent", os.path.join(mod_dir, "potted_plant_04"), col, parent=root,
                     location=(ns_x + 0.05, bed_y + 1.66, ns_top),
                     rotation=(0.0, 0.0, math.radians(20.0)), scale=0.80)
    bm_mg = bmesh.new(); bmesh.ops.create_cone(bm_mg, cap_ends=True, segments=24, radius1=0.042, radius2=0.044, depth=0.10)
    m_mg = bpy.data.meshes.new("CoffeeMugM"); bm_mg.to_mesh(m_mg); bm_mg.free(); set_smooth(m_mg)
    o_mg = bpy.data.objects.new("CoffeeMug", m_mg); o_mg.location = (ns_x - 0.12, bed_y + 1.32, ns_top + 0.05)
    o_mg.data.materials.append(make_pbr_mat("MugSakuraGlaze", (0.95, 0.80, 0.84, 1.0), 0.0, 0.22, coat=0.35))
    link_obj(o_mg, col); o_mg.parent = root

    # 6. ICONIC OFFICIAL MV PEDESTAL TABLE + SINGLE WHITE COSMOS FLOWER VASE (00:32-00:36!)
    pt_x, pt_y = 1.68, y_start + 13.05  # Near panoramic balcony window on right-foreground -> star of the 1-flow glide!
    lathe_mesh("MVPedestalTable", [
        (0.24, 0.0), (0.23, 0.022), (0.068, 0.09), (0.036, 0.36), (0.040, 0.66),
        (0.095, 0.72), (0.36, 0.735), (0.37, 0.76), (0.355, 0.775)
    ], (pt_x, pt_y, z_fl), mat_pedestal, segs=44)
    # Note: stray MVPedestalStool removed cleanly (looked like floating white "T" artifact from entrance angle).
    # Slender Frosted Bud Vase + Sculpted Single Tall-Stemmed White Cosmos Flower (signature MV hero detail!)
    vt_z = z_fl + 0.775
    lathe_mesh("MVBudVase", [
        (0.052, 0.0), (0.072, 0.07), (0.066, 0.14), (0.028, 0.22), (0.034, 0.29), (0.030, 0.29)
    ], (pt_x + 0.02, pt_y + 0.02, vt_z), mat_vase_gl, segs=32)
    # Graceful arched stem + 8 individually sculpted white cosmos petals + warm golden pollen center!
    bm_st = bmesh.new()
    st_pts = [(pt_x + 0.02, pt_y + 0.02, vt_z + 0.12 + k * 0.058) for k in range(8)]
    for k in range(7):
        p0 = Vector((st_pts[k][0] - 0.015 * (k / 7.0) ** 1.6, st_pts[k][1] + 0.01 * (k / 7.0), st_pts[k][2]))
        p1 = Vector((st_pts[k+1][0] - 0.015 * ((k+1) / 7.0) ** 1.6, st_pts[k+1][1] + 0.01 * ((k+1) / 7.0), st_pts[k+1][2]))
        d = p1 - p0; rot_s = d.normalized().to_track_quat('Z', 'Y').to_matrix().to_4x4()
        bmesh.ops.create_cone(bm_st, cap_ends=True, segments=8, radius1=0.006, radius2=0.005, depth=d.length + 0.005,
                              matrix=Matrix.Translation((p0 + p1) * 0.5) @ rot_s)
    m_st = bpy.data.meshes.new("MVCosmosStemM"); bm_st.to_mesh(m_st); bm_st.free(); set_smooth(m_st)
    o_st = bpy.data.objects.new("MVCosmosStem", m_st); o_st.data.materials.append(mat_stem)
    link_obj(o_st, col); o_st.parent = root
    fl_ctr = Vector((pt_x + 0.005, pt_y + 0.030, vt_z + 0.545))
    bm_pl = bmesh.new(); bmesh.ops.create_uvsphere(bm_pl, u_segments=14, v_segments=10, radius=0.026)
    for v in bm_pl.verts: v.co.z *= 0.55
    m_pl = bpy.data.meshes.new("MVCosmosPollenM"); bm_pl.to_mesh(m_pl); bm_pl.free(); set_smooth(m_pl)
    o_pl = bpy.data.objects.new("MVCosmosPollen", m_pl); o_pl.location = fl_ctr
    o_pl.rotation_euler = (math.radians(-16.0), math.radians(-22.0), 0.0)
    o_pl.data.materials.append(mat_pollen); link_obj(o_pl, col); o_pl.parent = root
    bm_pt = bmesh.new()
    for p_k in range(8):
        ang = 2.0 * math.pi * p_k / 8.0
        r_m = Matrix.Rotation(ang, 4, 'Z') @ Matrix.Rotation(math.radians(16.0), 4, 'Y')
        ret_p = bmesh.ops.create_uvsphere(bm_pt, u_segments=10, v_segments=6, radius=1.0)
        for v in ret_p["verts"]:
            v.co = Vector((v.co.x * 0.052 + 0.062, v.co.y * 0.024, v.co.z * 0.005))
            v.co = r_m @ v.co
    m_pt = bpy.data.meshes.new("MVCosmosPetalsM"); bm_pt.to_mesh(m_pt); bm_pt.free(); set_smooth(m_pt)
    o_pt = bpy.data.objects.new("MVCosmosPetals", m_pt); o_pt.location = fl_ctr
    o_pt.rotation_euler = (math.radians(-16.0), math.radians(-22.0), 0.0)
    o_pt.data.materials.append(mat_petal); link_obj(o_pt, col); o_pt.parent = root

    # 7. Floor Money-Tree tucked neatly beside left balcony curtain (balanced green botanical accent)
    bm_pot = bmesh.new()
    bmesh.ops.create_cone(bm_pot, cap_ends=True, segments=28, radius1=0.20, radius2=0.25, depth=0.40)
    m_pot = bpy.data.meshes.new("FloorPlanterM"); bm_pot.to_mesh(m_pot); bm_pot.free(); set_smooth(m_pot)
    o_pot = bpy.data.objects.new("FloorPlanter", m_pot)
    o_pot.location = (-width*0.5 + 0.85, y_start + length - 1.65, z_fl + 0.20)
    o_pot.data.materials.append(mat_pedestal)
    link_obj(o_pot, col); o_pot.parent = root
    import_cc0_model("RealFloorTree", os.path.join(mod_dir, "pachira_aquatica_01"), col, parent=root,
                     location=(-width*0.5 + 0.85, y_start + length - 1.65, z_fl + 0.30),
                     rotation=(0.0, 0.0, math.radians(35.0)), scale=0.86, pick_mesh_indices=[3, 7])

    # 8. ENRICHED OFFICIAL MV NINA AI INTERIOR STORYTELLING (Fills empty floor/wall zones with 0% collisions!)
    # 8A. Signature MV Vertical Striped Accent Wall Paneling behind Bed (Official MV 01:52-02:04!)
    mat_batten_rose = make_pbr_mat("MVWallBattenRose", (0.84, 0.50, 0.60, 1.0), metallic=0.0, roughness=0.86, coat=0.0, spec=0.10)
    mat_batten_teal = make_pbr_mat("MVWallBattenTeal", (0.22, 0.42, 0.48, 1.0), metallic=0.0, roughness=0.88, coat=0.0, spec=0.10)
    for bi_w in range(15):
        by_b = bed_y - 2.10 + bi_w * 0.30
        b_mat = mat_batten_rose if (bi_w % 2 == 0) else mat_batten_teal
        box(f"MVBedWallBatten_{bi_w}", (width * 0.5 - 0.168, by_b, z_fl + 2.38), (0.024, 0.11, 2.52), b_mat, bev_w=0.004)

    # 8B. Right-Wall Curated Console + Mantel Clock + Books + Standing Frame + MV Calendar & Fence Gallery (Y=19.5..24.4!)
    rc_x = width * 0.5 - 0.44
    rc_y = y_start + 11.30  # Y = 20.30 (clean 0.90m north of North Nightstand, 0.60m south of Pedestal Table!)
    box("MVRightConsoleBody", (rc_x, rc_y, z_fl + 0.42), (0.44, 1.56, 0.68), mat_nightstd, bev_w=0.012)
    for lx in (-0.17, 0.17):
        for ly in (-0.68, 0.68):
            lathe_mesh(f"MVRCLeg_{lx:.2f}_{ly:.2f}", [(0.015, 0.0), (0.021, 0.09)], (rc_x + lx, rc_y + ly, z_fl), mat_bed_wood, segs=12)
    box("MVRightConsoleTop", (rc_x, rc_y, z_fl + 0.775), (0.48, 1.62, 0.030), mat_pedestal, bev_w=0.008)
    rc_top = z_fl + 0.790
    import_cc0_model("RightConsoleClock", os.path.join(mod_dir, "mantel_clock_01"), col, parent=root,
                     location=(rc_x - 0.02, rc_y - 0.36, rc_top),
                     rotation=(0.0, 0.0, math.radians(-82.0)), scale=0.92)
    import_cc0_model("RightConsoleFrame", os.path.join(mod_dir, "standing_picture_frame_01"), col, parent=root,
                     location=(rc_x + 0.02, rc_y + 0.02, rc_top),
                     rotation=(0.0, 0.0, math.radians(-105.0)), scale=1.05)
    import_cc0_model("RightConsoleBooks", os.path.join(mod_dir, "book_encyclopedia_set_01"), col, parent=root,
                     location=(rc_x - 0.01, rc_y + 0.42, rc_top),
                     rotation=(0.0, 0.0, math.radians(-90.0)), scale=1.05)
    if tex_assets_dir:
        fp_cal = os.path.join(tex_assets_dir, "mv_calendar_grid.png")
        if os.path.exists(fp_cal):
            cal_art = build_oled_frame(
                "AptMVCalendarArtR", col, w=0.8533, h=1.28, depth=0.026, radius=0.010, bezel_pad=0.028,
                image_path=fp_cal, bezel_color=(0.06, 0.09, 0.14, 1.0), bezel_rough=0.42, bezel_metal=0.45,
                emission_strength=0.42
            )
            cal_art["root"].location = (width * 0.5 - 0.20, rc_y, 0.54)
            cal_art["root"].rotation_euler = (0.0, 0.0, math.radians(-90.0))
            cal_art["root"].parent = root
        fp_fence = os.path.join(tex_assets_dir, "mv_clips", "poster_1_fence.jpg")
        if os.path.exists(fp_fence):
            fence_art = build_oled_frame(
                "AptMVFenceArtR", col, w=1.28, h=0.72, depth=0.026, radius=0.010, bezel_pad=0.028,
                image_path=fp_fence, bezel_color=(0.06, 0.09, 0.14, 1.0), bezel_rough=0.42, bezel_metal=0.45,
                emission_strength=0.40
            )
            fence_art["root"].location = (width * 0.5 - 0.20, y_start + 13.85, 0.58)
            fence_art["root"].rotation_euler = (0.0, 0.0, math.radians(-90.0))
            fence_art["root"].parent = root
        fp_kanji = os.path.join(tex_assets_dir, "mv_kanji_crest_4k.png")
        if os.path.exists(fp_kanji):
            kj_art = build_oled_frame(
                "AptMVKanjiArtL", col, w=0.82, h=0.82, depth=0.024, radius=0.010, bezel_pad=0.026,
                image_path=fp_kanji, bezel_color=(0.06, 0.09, 0.14, 1.0), bezel_rough=0.42, bezel_metal=0.45,
                emission_strength=0.44
            )
            kj_art["root"].location = (-width * 0.5 + 0.20, y_start + 5.25, 0.56)
            kj_art["root"].rotation_euler = (0.0, 0.0, math.radians(90.0))
            kj_art["root"].parent = root

    # 8C. Left Entrance Plant Stand (between interior door Y=12.4 and TV credenza Y=16.8)
    lathe_mesh("MVEntranceStand", [
        (0.16, 0.0), (0.15, 0.02), (0.042, 0.07), (0.028, 0.54), (0.14, 0.58), (0.15, 0.60)
    ], (-width * 0.5 + 0.48, y_start + 5.25, z_fl), mat_pedestal, segs=32)
    import_cc0_model("EntrancePlant", os.path.join(mod_dir, "potted_plant_04"), col, parent=root,
                     location=(-width * 0.5 + 0.48, y_start + 5.25, z_fl + 0.60),
                     rotation=(0.0, 0.0, math.radians(38.0)), scale=1.05)

    # 8D. Mid-Century Balcony Reading Chair on Right Corner (frames pedestal cosmos vase & balcony view!)
    chair_o = import_cc0_model(
        "BalcLoungeChair", os.path.join(mod_dir, "mid_century_lounge_chair"), col, parent=root,
        location=(2.46, y_start + 14.85, z_fl),
        rotation=(0.0, 0.0, math.radians(-136.0)), scale=0.76
    )
    if chair_o:
        mat_chair_fab = make_pbr_mat("MVChairSakuraFabric", (0.78, 0.48, 0.58, 1.0), metallic=0.0, roughness=0.90, coat=0.0, spec=0.08)
        for ch in chair_o.children_recursive:
            if ch.type == 'MESH' and ch.data:
                for si, ms in enumerate(ch.data.materials):
                    mn = (ms.name if ms else "").lower()
                    if any(k in mn for k in ("fabric", "cushion", "leather", "cloth", "seat")):
                        ch.data.materials[si] = mat_chair_fab

    # 8E. Central Living Lounge Zone (Second Woven Rug + Low Coffee Table + Iconic "さよなら" Smartphone + Cassette!)
    mat_rug_lounge = make_pbr_mat("AptLoungeRugMat", (0.20, 0.34, 0.42, 1.0), metallic=0.0, roughness=0.94, coat=0.0, spec=0.06)
    box("AptLoungeRug", (-0.18, y_start + 11.75, z_fl + 0.005), (2.55, 3.15, 0.010), mat_rug_lounge, bev_w=0.003)
    ct_x, ct_y = -0.22, y_start + 11.70
    import_cc0_model("AptCoffeeTable", os.path.join(mod_dir, "modern_coffee_table_01"), col, parent=root,
                     location=(ct_x, ct_y, z_fl),
                     rotation=(0.0, 0.0, math.radians(90.0)), scale=0.92)
    ct_top = z_fl + 0.390 * 0.92
    import_cc0_model("CoffeeTableCassette", os.path.join(mod_dir, "cassette_player"), col, parent=root,
                     location=(ct_x - 0.28, ct_y + 0.14, ct_top),
                     rotation=(0.0, 0.0, math.radians(22.0)), scale=0.92)
    # Iconic "さよなら" Smartphone resting on the coffee table (story anchor from Thanatos no Yuwaku!)
    if tex_assets_dir:
        fp_phone = os.path.join(tex_assets_dir, "phone_sayonara.png")
        if os.path.exists(fp_phone):
            ph_frame = build_oled_frame(
                "AptSayonaraPhone", col, w=0.1294, h=0.230, depth=0.011, radius=0.016, bezel_pad=0.006,
                image_path=fp_phone, bezel_color=(0.04, 0.05, 0.08, 1.0), bezel_rough=0.22, bezel_metal=0.88,
                emission_strength=3.20, physical_glass=True
            )
            ph_frame["root"].location = (ct_x + 0.18, ct_y - 0.10, ct_top + 0.009)
            ph_frame["root"].rotation_euler = (math.radians(-90.0), 0.0, math.radians(-26.0))
            ph_frame["root"].parent = root
            ld_ph = bpy.data.lights.new("AptPhoneBounce", type='POINT')
            ld_ph.energy = 7.5; ld_ph.shadow_soft_size = 0.10; ld_ph.color = (0.86, 0.90, 1.00)
            lo_ph = bpy.data.objects.new("AptPhoneBounce", ld_ph)
            lo_ph.location = (ct_x + 0.18, ct_y - 0.10, ct_top + 0.085)
            lo_ph.visible_camera = False; lo_ph.visible_glossy = True
            link_obj(lo_ph, col); lo_ph.parent = root

    # 8F. Delicate Scattered Nina Ai Magenta-Sakura Petals around Pedestal Table Base (MV signature accent!)
    mat_floor_petal = make_pbr_mat("MVFloorPetalMagenta", (0.94, 0.22, 0.46, 1.0), metallic=0.0, roughness=0.68, coat=0.0,
                                   emission=(0.94, 0.22, 0.46, 1.0), emission_str=0.18)
    bm_fp = bmesh.new()
    for p_i, (px_o, py_o, p_ang, p_sc) in enumerate([
        (-0.34, -0.22, 18, 0.036), (-0.18, -0.42, 64, 0.028), (0.28, -0.30, 112, 0.034),
        ( 0.42,  0.12, 42, 0.026), (-0.42,  0.18, 145, 0.032), (0.12,  0.38, 88, 0.030),
        (-0.08,  0.26, 15, 0.024), ( 0.32,  0.34, 130, 0.028),
    ]):
        rm_fp = Matrix.Translation((pt_x + px_o, pt_y + py_o, z_fl + 0.002)) @ Matrix.Rotation(math.radians(p_ang), 4, 'Z')
        ret_fp = bmesh.ops.create_uvsphere(bm_fp, u_segments=8, v_segments=5, radius=1.0)
        for v in ret_fp["verts"]:
            v.co = rm_fp @ Vector((v.co.x * p_sc, v.co.y * p_sc * 0.52, v.co.z * 0.003))
    m_fp = bpy.data.meshes.new("MVFloorPetalsM"); bm_fp.to_mesh(m_fp); bm_fp.free(); set_smooth(m_fp)
    o_fp = bpy.data.objects.new("MVFloorPetals", m_fp); o_fp.data.materials.append(mat_floor_petal)
    o_fp.visible_shadow = True; link_obj(o_fp, col); o_fp.parent = root

    # 8G. Overhead CC0 Modern Ceiling Pendant Lamp above Lounge Coffee Table (safe clearance Z >= +1.28!)
    pend_o = import_cc0_model(
        "AptCeilingPendant", os.path.join(mod_dir, "modern_ceiling_lamp_01"), col, parent=root,
        location=(ct_x, ct_y, z_fl + height - 0.94),
        rotation=(0.0, 0.0, 0.0), scale=0.84
    )
    if pend_o:
        for ch in pend_o.children_recursive:
            if ch.type == 'MESH':
                ch.visible_shadow = False
    ld_pend = bpy.data.lights.new("AptPendantGlow", type='POINT')
    ld_pend.energy = 72.0; ld_pend.shadow_soft_size = 0.42; ld_pend.color = (1.0, 0.80, 0.72)
    lo_pend = bpy.data.objects.new("AptPendantGlow", ld_pend)
    lo_pend.location = (ct_x, ct_y, z_fl + height - 1.04)
    lo_pend.visible_glossy = False
    link_obj(lo_pend, col); lo_pend.parent = root

    # --- OFFICIAL MV SOFT STYLIZED ANIME-3D CYCLES LIGHTING (BALANCED DYNAMIC RANGE + CLEAN PASTEL SHADOW DEPTH!) ---
    def add_area(nm, loc, rot, sx, sy, energy, col_rgb):
        ld = bpy.data.lights.new(nm, type='AREA')
        ld.shape = 'RECTANGLE'; ld.size = sx; ld.size_y = sy
        ld.energy = energy; ld.color = col_rgb
        lo = bpy.data.objects.new(nm, ld)
        lo.location = loc; lo.rotation_euler = rot
        link_obj(lo, col); lo.parent = root
        return lo

    # Cozy soft diffused glow from the Classic Flared-Shade Bedside Lamp!
    ld_bl = bpy.data.lights.new("MVBedLampGlow", type='POINT')
    ld_bl.energy = 95.0; ld_bl.shadow_soft_size = 0.38; ld_bl.color = (1.0, 0.78, 0.68)
    lo_bl = bpy.data.objects.new("MVBedLampGlow", ld_bl)
    lo_bl.location = (lamp_nx - 0.05, lamp_ny, ns_top + 0.40)
    lo_bl.visible_glossy = False
    link_obj(lo_bl, col); lo_bl.parent = root

    # Moderate Overhead Ambient Sakura-Blush Wash (-46%: preserves soft pastel pink-blue & OIDN-clean shadows!)
    cove_l = add_area("AptSakuraCoveFill", (0.0, y_start + 8.8, z_fl + height - 0.32),
                      (0.0, 0.0, 0.0), 5.6, 9.5, 105.0, (1.0, 0.62, 0.76))
    cove_l.visible_camera = False; cove_l.visible_glossy = False

    # Moderate cool aqua-teal twilight fill (-48%: sculpts bed, pedestal table & paneled door without flattening!)
    sf_l = add_area("AptRoomSoftFill", (-0.8, y_start + 4.2, z_fl + 2.4),
             (math.radians(74.0), 0.0, math.radians(-16.0)), 4.6, 2.8, 70.0, (0.64, 0.86, 0.96))
    sf_l.visible_glossy = False; sf_l.visible_camera = False

    # Sculpted Official MV Aqua-Teal twilight moonlight shaft streaming IN through balcony curtains!
    moon_l = add_area("AptMoonStream", (0.0, y_start + length + 0.6, z_fl + 2.2),
                      (math.radians(-78.0), 0.0, 0.0), 3.6, 2.4, 185.0, (0.38, 0.82, 0.98))
    moon_l.visible_glossy = False

    # Focused Coral-Sakura screen bounce from 65" OLED TV into the bedroom!
    mv_b = add_area("AptMVBounce", (-2.2, y_start + 7.8, 0.25),
                    (math.radians(90.0), 0.0, math.radians(48.0)), 2.4, 1.4, 75.0, (1.0, 0.52, 0.72))
    mv_b.visible_camera = False; mv_b.visible_glossy = False

    # --- DEEP FLOOR-TO-CEILING BALCONY WINDOW PORTAL AT Y = y_start + length (Y = 26.0) ---
    y_win = y_start + length
    win_w, win_h = 5.4, 3.20
    side_w = (width - win_w) * 0.5
    z_wc = z_fl + 0.28 + win_h * 0.5
    box("WinWallL", (-width*0.5 + side_w*0.5, y_win, z_fl + height*0.5), (side_w, 0.44, height + 0.2), mat_wall_l)
    box("WinWallR", ( width*0.5 - side_w*0.5, y_win, z_fl + height*0.5), (side_w, 0.44, height + 0.2), mat_wall_r)
    box("WinTop",   (0.0, y_win, z_fl + height - 0.24), (win_w + 0.2, 0.44, 0.48), mat_wall_l)
    box("WinBot",   (0.0, y_win, z_fl + 0.14), (win_w + 0.2, 0.44, 0.28), mat_wall_l)
    box("WinSill",  (0.0, y_win - 0.08, z_fl + 0.29), (win_w + 0.2, 0.54, 0.055), mat_ink_trim)
    box("WinHead",  (0.0, y_win - 0.04, z_fl + 0.28 + win_h), (win_w + 0.2, 0.48, 0.065), mat_alum)
    box("WinJambL", (-win_w*0.5, y_win - 0.04, z_wc), (0.08, 0.48, win_h), mat_alum)
    box("WinJambR", ( win_w*0.5, y_win - 0.04, z_wc), (0.08, 0.48, win_h), mat_alum)
    box("CurtainTrack", (0.0, y_win - 0.62, z_fl + height - 0.14), (win_w + 1.2, 0.04, 0.03), mat_alum)
    build_draped_linen_curtain("CurtainL", col, -win_w*0.50, y_win - 0.66, z_fl + height*0.5 - 0.06, 1.05, height - 0.20, -1.0, mat_curtain, root)
    build_draped_linen_curtain("CurtainR", col,  win_w*0.50, y_win - 0.66, z_fl + height*0.5 - 0.06, 1.05, height - 0.20,  1.0, mat_curtain, root)
    # Soft Sheer Inner Voile Curtain Layer catching aqua-sakura moonlight from Tokyo canyon!
    mat_sheer = bpy.data.materials.new("AptSheerVoileMat")
    mat_sheer.use_nodes = True
    snt = mat_sheer.node_tree; snt.nodes.clear()
    s_out = snt.nodes.new("ShaderNodeOutputMaterial")
    s_tr  = snt.nodes.new("ShaderNodeBsdfTransparent")
    s_bs  = snt.nodes.new("ShaderNodeBsdfPrincipled")
    s_bs.inputs["Base Color"].default_value = (0.76, 0.88, 0.96, 1.0)
    s_bs.inputs["Roughness"].default_value = 0.88
    s_bs.inputs["Emission Color"].default_value = (0.52, 0.80, 0.94, 1.0)
    s_bs.inputs["Emission Strength"].default_value = 0.16
    s_mx  = snt.nodes.new("ShaderNodeMixShader"); s_mx.inputs["Fac"].default_value = 0.28
    snt.links.new(s_tr.outputs["BSDF"], s_mx.inputs[1])
    snt.links.new(s_bs.outputs["BSDF"], s_mx.inputs[2])
    snt.links.new(s_mx.outputs["Shader"], s_out.inputs["Surface"])
    sh_l = build_draped_linen_curtain("SheerCurtainL", col, -win_w*0.31, y_win - 0.52, z_fl + height*0.5 - 0.06, 0.60, height - 0.24, -1.0, mat_sheer, root)
    sh_r = build_draped_linen_curtain("SheerCurtainR", col,  win_w*0.31, y_win - 0.52, z_fl + height*0.5 - 0.06, 0.60, height - 0.24,  1.0, mat_sheer, root)
    sh_l.visible_shadow = False; sh_r.visible_shadow = False
    box("BalcDeck", (0.0, y_win + 1.1, z_fl - 0.08), (win_w + 2.2, 2.2, 0.22), mat_alum)
    box("BalcRailTop", (0.0, y_win + 1.85, z_fl + 1.16), (win_w + 2.0, 0.052, 0.052), mat_alum)
    box("BalcRailMid", (0.0, y_win + 1.85, z_fl + 0.64), (win_w + 2.0, 0.024, 0.024), mat_alum)
    for px in (-2.4, -1.2, 0.0, 1.2, 2.4):
        box(f"BalcPost_{px}", (px, y_win + 1.85, z_fl + 0.58), (0.036, 0.036, 1.18), mat_alum)
    import_cc0_model("BalcACUnit", os.path.join(mod_dir, "exterior_aircon_unit"), col, parent=root,
                     location=(2.35, y_win + 1.02, z_fl + 0.03),
                     rotation=(0.0, 0.0, math.radians(-90.0)), scale=0.84, pick_mesh_indices=[0])

    return root

# ---------------------------------------------------------------------------
# ZONE 2: 100% WATERTIGHT ARCHITECTURAL TOKYO NIGHT SKYLINE CANYON!
# ZERO floating kitbash cards! Real concrete 2K PBR towers + extruded balconies,
# mullions, recessed dark reflective glass, warm lit rooms inside, wet asphalt street!
# ---------------------------------------------------------------------------
def build_hyperreal_tokyo_canyon(col, cc0_dir, tex_assets_dir=None, y_start=29.0, y_end=96.0, roof_clearance_z=None):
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
    # Authentic Yoru ni Kakeru Official MV Window Glows: Calibrated lower luminance so 3D lyrics pop crisply with ZERO white-on-white glare!
    mat_w_warm  = make_pbr_mat("TkyWinSakura", (0.94, 0.36, 0.56, 1.0), 0.0, 0.3, 0.0, emission=(0.88, 0.30, 0.52, 1.0), emission_str=1.22)
    mat_w_ivor  = make_pbr_mat("TkyWinIce",    (0.48, 0.66, 0.90, 1.0), 0.0, 0.3, 0.0, emission=(0.42, 0.58, 0.84, 1.0), emission_str=0.88)
    mat_w_rose  = make_pbr_mat("TkyWinMint",   (0.28, 0.78, 0.76, 1.0), 0.0, 0.3, 0.0, emission=(0.24, 0.72, 0.72, 1.0), emission_str=1.15)
    mat_beacon  = make_pbr_mat("TkyMagentaBcn",(1.0, 0.10, 0.42, 1.0),  0.0, 0.1, 0.0, emission=(1.0, 0.08, 0.40, 1.0),  emission_str=5.6)

    bm_ca, bm_cb, bm_mul, bm_gl = bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new()
    bm_ww, bm_wi, bm_wr, bm_bc  = bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new()

    def add_box(bm, cx, cy, cz, sx, sy, sz):
        r = bmesh.ops.create_cube(bm, size=1.0)
        for v in r["verts"]:
            v.co.x = v.co.x * sx + cx; v.co.y = v.co.y * sy + cy; v.co.z = v.co.z * sz + cz

    # 1. Dense Watertight Tokyo High-Rise Corridor along Left & Right (|X| >= 8.2m -> clean open sky corridor!)
    row0_facades = []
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
                if row == 0:
                    row0_facades.append((int(side), y - bd * 0.5, y + bd * 0.5, abs(face_x)))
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
                    # Keep central lyric sightline (row==0, Z=-0.5..5.2) calm while preserving exact building RNG layout!
                    in_lyric_band_old = (row == 0 and (-0.4 <= z_f <= 3.0))
                    win_thresh = 0.93 if in_lyric_band_old else 0.52
                    in_lyric_band_wide = (row == 0 and (-0.5 <= z_f <= 5.2))
                    for bay in (-0.34, -0.11, 0.11, 0.34):
                        r_win = rng.random()
                        if r_win > win_thresh:
                            p_col = rng.random()
                            if (not in_lyric_band_wide) or (r_win > 0.96):
                                bm_w = bm_ww if p_col < 0.56 else (bm_wi if p_col < 0.80 else bm_wr)
                                add_box(bm_w, face_x - side * 0.09, y + bay * bd, z_f + 1.15, 0.04, bd * 0.18, 1.35)
                    for bay in (-0.32, 0.0, 0.32):
                        r_win = rng.random()
                        if r_win > (0.88 if in_lyric_band_old else 0.50):
                            p_col = rng.random()
                            if (not in_lyric_band_wide) or (r_win > 0.94):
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
    dt_bsdf.inputs["Metallic"].default_value = 0.42
    dt_bsdf.inputs["Roughness"].default_value = 0.28
    dt_bsdf.inputs["Coat Weight"].default_value = 0.55
    dt_bsdf.inputs["Coat Roughness"].default_value = 0.10
    dt_tc = dt_nt.nodes.new("ShaderNodeTexCoord")
    dt_br = dt_nt.nodes.new("ShaderNodeTexBrick")
    dt_br.offset = 0.0; dt_br.squash = 1.0
    dt_br.inputs["Scale"].default_value = 1.35
    dt_br.inputs["Mortar Size"].default_value = 0.045
    dt_br.inputs["Mortar Smooth"].default_value = 0.1
    dt_br.inputs["Brick Width"].default_value = 0.75
    dt_br.inputs["Row Height"].default_value = 0.38
    dt_br.inputs["Color1"].default_value = (0.012, 0.032, 0.110, 1.0)
    dt_br.inputs["Color2"].default_value = (0.026, 0.062, 0.175, 1.0)
    dt_br.inputs["Mortar"].default_value = (0.005, 0.012, 0.042, 1.0)
    dt_em = dt_nt.nodes.new("ShaderNodeTexBrick")
    dt_em.offset = 0.0; dt_em.squash = 1.0
    dt_em.inputs["Scale"].default_value = 1.35
    dt_em.inputs["Mortar Size"].default_value = 0.12
    dt_em.inputs["Brick Width"].default_value = 0.75
    dt_em.inputs["Row Height"].default_value = 0.38
    dt_em.inputs["Color1"].default_value = (0.008, 0.024, 0.075, 1.0)
    dt_em.inputs["Color2"].default_value = (0.055, 0.115, 0.220, 1.0)
    dt_em.inputs["Mortar"].default_value = (0.0, 0.0, 0.0, 1.0)
    dt_nt.links.new(dt_tc.outputs["Object"], dt_br.inputs["Vector"])
    dt_nt.links.new(dt_tc.outputs["Object"], dt_em.inputs["Vector"])
    dt_nt.links.new(dt_br.outputs["Color"], dt_bsdf.inputs["Base Color"])
    dt_nt.links.new(dt_em.outputs["Color"], dt_bsdf.inputs["Emission Color"])
    dt_bsdf.inputs["Emission Strength"].default_value = 0.45

    bm_dt = bmesh.new()
    for ix in range(-10, 11):
        hx = ix * 4.2 + rng.uniform(-0.8, 0.8)
        hy = rng.uniform(102.0, 128.0)
        hbw = rng.uniform(3.6, 5.8)
        hbh = rng.uniform(22.0, 44.0) if abs(ix) >= 2 else rng.uniform(16.0, 28.0)
        if roof_clearance_z is not None and hy < 120.0 and abs(hx) < 24.0:
            hbh = min(hbh, max(12.0, roof_clearance_z + 14.0 - 9.4))
        zt = -14.0 + hbh
        # Lower tower shaft + stepped upper architectural crown + spire/beacon
        add_box(bm_dt, hx, hy, -14.0 + hbh * 0.5, hbw, 4.8, hbh)
        add_box(bm_dt, hx, hy, zt + 1.4, hbw * 0.68, 3.4, 2.8)
        add_box(bm_mul, hx, hy, zt + 3.4, hbw * 0.36, 2.2, 1.2)
        if rng.random() > 0.42:
            add_box(bm_mul, hx, hy, zt + 6.2, 0.08, 0.08, 5.2)
            add_box(bm_bc,  hx, hy, zt + 8.85, 0.24, 0.24, 0.24)
        # Fine realistic horizontal ribbon micro-windows (kept strictly clear of central lyric band Z=-1.8..+5.2 in center!)
        for zf in range(-10, int(zt - 1.4), 2):
            if abs(ix) <= 2 and (-1.8 <= zf <= 2.2):
                continue
            quiet_center = (abs(ix) <= 3 and (-1.8 <= zf <= 5.2))
            if rng.random() > 0.48:
                for b_off in (-0.34, -0.12, 0.12, 0.34):
                    if rng.random() > 0.48:
                        p_dw = rng.random()
                        if not quiet_center:
                            add_box(bm_ww if p_dw < 0.70 else bm_wi, hx + b_off * hbw, hy - 2.45, float(zf), hbw * 0.13, 0.04, 0.30)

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
        link_obj(o, col); o.parent = root

    # Subtle translucent Tokyo night atmospheric depth mist sheets (softens distant canyon into cinematic twilight air!)
    mat_haze = bpy.data.materials.new("TkyNightMist")
    mat_haze.use_nodes = True
    hnt = mat_haze.node_tree; hnt.nodes.clear()
    h_out = hnt.nodes.new("ShaderNodeOutputMaterial")
    h_tr  = hnt.nodes.new("ShaderNodeBsdfTransparent")
    h_em  = hnt.nodes.new("ShaderNodeEmission")
    h_em.inputs["Color"].default_value = (0.022, 0.052, 0.165, 1.0)
    h_em.inputs["Strength"].default_value = 0.90
    h_mx  = hnt.nodes.new("ShaderNodeMixShader"); h_mx.name = "NightMistMix"
    h_mx.inputs["Fac"].default_value = 0.14
    hnt.links.new(h_tr.outputs["BSDF"], h_mx.inputs[1])
    hnt.links.new(h_em.outputs["Emission"], h_mx.inputs[2])
    hnt.links.new(h_mx.outputs["Shader"], h_out.inputs["Surface"])
    for hy_m, h_idx in ((86.0, 0), (100.0, 1)):
        bm_h = bmesh.new(); bmesh.ops.create_grid(bm_h, x_segments=1, y_segments=1, size=1.0)
        mh = bpy.data.meshes.new(f"TkyMistM_{h_idx}"); bm_h.to_mesh(mh); bm_h.free()
        oh = bpy.data.objects.new(f"TkyMist_{h_idx}", mh)
        if roof_clearance_z is not None:
            # Clamp night mist strictly to Z=[-12..+16m] inside canyon (ZERO dark navy veil slicing rooftop!)
            oh.location = (0.0, hy_m, 2.0)
            oh.rotation_euler = (math.pi * 0.5, 0.0, 0.0)
            oh.scale = (55.0, 14.0, 1.0)
        else:
            oh.location = (0.0, hy_m, 4.0)
            oh.rotation_euler = (math.pi * 0.5, 0.0, 0.0)
            oh.scale = (55.0, 32.0, 1.0)
        oh.data.materials.append(mat_haze)
        oh.visible_shadow = False; oh.visible_diffuse = False; oh.visible_glossy = False
        link_obj(oh, col); oh.parent = root

    if roof_clearance_z is not None:
        # 2 luminous soft-feathered pastel dawn cloud wisps (radial UV falloff -> ZERO hard edges, ZERO muddy brown under AgX!)
        mat_sc = bpy.data.materials.new("TkySkyCloudLayerMat")
        mat_sc.use_nodes = True
        sc_nt = mat_sc.node_tree; sc_nt.nodes.clear()
        sc_out = sc_nt.nodes.new("ShaderNodeOutputMaterial")
        sc_tr  = sc_nt.nodes.new("ShaderNodeBsdfTransparent")
        sc_em  = sc_nt.nodes.new("ShaderNodeEmission")
        sc_em.inputs["Strength"].default_value = 1.65
        sc_tint = sc_nt.nodes.new("ShaderNodeRGB"); sc_tint.name = "CloudTint"
        sc_tint.outputs[0].default_value = (1.00, 0.78, 0.86, 1.0)
        sc_nt.links.new(sc_tint.outputs[0], sc_em.inputs["Color"])
        sc_tc = sc_nt.nodes.new("ShaderNodeTexCoord")
        sc_ns = sc_nt.nodes.new("ShaderNodeTexNoise")
        sc_ns.inputs["Scale"].default_value = 3.2; sc_ns.inputs["Detail"].default_value = 5.0; sc_ns.inputs["Roughness"].default_value = 0.58
        sc_nt.links.new(sc_tc.outputs["UV"], sc_ns.inputs["Vector"])
        sc_rmp = sc_nt.nodes.new("ShaderNodeValToRGB")
        sc_rmp.color_ramp.elements[0].position = 0.48; sc_rmp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
        sc_rmp.color_ramp.elements[1].position = 0.80; sc_rmp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
        sc_nt.links.new(sc_ns.outputs["Fac"], sc_rmp.inputs["Fac"])
        # Smooth radial edge vignette so cloud quads melt organically into sky
        sc_sub = sc_nt.nodes.new("ShaderNodeVectorMath"); sc_sub.operation = 'SUBTRACT'; sc_sub.inputs[1].default_value = (0.5, 0.5, 0.0)
        sc_len = sc_nt.nodes.new("ShaderNodeVectorMath"); sc_len.operation = 'LENGTH'
        sc_vrmp = sc_nt.nodes.new("ShaderNodeValToRGB")
        sc_vrmp.color_ramp.interpolation = 'EASE'
        sc_vrmp.color_ramp.elements[0].position = 0.12; sc_vrmp.color_ramp.elements[0].color = (1.0, 1.0, 1.0, 1.0)
        sc_vrmp.color_ramp.elements[1].position = 0.48; sc_vrmp.color_ramp.elements[1].color = (0.0, 0.0, 0.0, 1.0)
        sc_nt.links.new(sc_tc.outputs["UV"], sc_sub.inputs[0])
        sc_nt.links.new(sc_sub.outputs["Vector"], sc_len.inputs[0])
        sc_nt.links.new(sc_len.outputs["Value"], sc_vrmp.inputs["Fac"])
        sc_m1 = sc_nt.nodes.new("ShaderNodeMath"); sc_m1.operation = 'MULTIPLY'
        sc_nt.links.new(sc_rmp.outputs["Color"], sc_m1.inputs[0])
        sc_nt.links.new(sc_vrmp.outputs["Color"], sc_m1.inputs[1])
        sc_alpha = sc_nt.nodes.new("ShaderNodeValue"); sc_alpha.name = "CloudAlpha"; sc_alpha.outputs[0].default_value = 0.0
        sc_mul = sc_nt.nodes.new("ShaderNodeMath"); sc_mul.operation = 'MULTIPLY'
        sc_nt.links.new(sc_m1.outputs["Value"], sc_mul.inputs[0])
        sc_nt.links.new(sc_alpha.outputs[0], sc_mul.inputs[1])
        sc_mx = sc_nt.nodes.new("ShaderNodeMixShader")
        sc_nt.links.new(sc_mul.outputs["Value"], sc_mx.inputs["Fac"])
        sc_nt.links.new(sc_tr.outputs["BSDF"], sc_mx.inputs[1])
        sc_nt.links.new(sc_em.outputs["Emission"], sc_mx.inputs[2])
        sc_nt.links.new(sc_mx.outputs["Shader"], sc_out.inputs["Surface"])
        for ci_c, (cy_c, cz_c) in enumerate(((78.0, 17.5), (84.0, 23.5))):
            bm_c = bmesh.new(); bmesh.ops.create_grid(bm_c, x_segments=1, y_segments=1, size=1.0)
            uv_c = bm_c.loops.layers.uv.new("UVMap")
            for f_c in bm_c.faces:
                for lp_c in f_c.loops:
                    lp_c[uv_c].uv = ((lp_c.vert.co.x + 1.0) * 0.5, (lp_c.vert.co.y + 1.0) * 0.5)
            mc = bpy.data.meshes.new(f"TkySkyCloudM_{ci_c}"); bm_c.to_mesh(mc); bm_c.free()
            oc = bpy.data.objects.new(f"TkySkyCloud_{ci_c}", mc)
            oc.location = (0.0, cy_c, cz_c)
            oc.scale = (34.0, 24.0, 1.0)
            oc.data.materials.append(mat_sc)
            oc.visible_shadow = False; oc.visible_diffuse = False; oc.visible_glossy = False
            link_obj(oc, col); oc.parent = root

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

    # Real Poly Haven CC0 Street Lamps spaced cleanly along sidewalks (soft warm glow down onto wet asphalt - ZERO blinding orbs in camera eye!)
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
                # Official MV Aqua-Mint & Sakura-Coral downward street spotlights casting vivid reflections on wet asphalt!
                ld = bpy.data.lights.new(f"StSpot_{int(side)}_{int(ly)}", type='SPOT')
                ld.energy = 340.0; ld.spot_size = math.radians(105.0); ld.spot_blend = 0.65
                ld.shadow_soft_size = 0.45
                ld.color = (0.42, 0.88, 0.96) if (int(ly) % 32 == 6) else (1.0, 0.46, 0.68)
                lo = bpy.data.objects.new(f"StSpot_{int(side)}_{int(ly)}", ld)
                lo.location = (side * 6.8, ly, -6.4)
                lo.rotation_euler = (0.0, 0.0, 0.0)
                link_obj(lo, col); lo.parent = root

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

    # V19 FORMAL 3D HERO EXCLUSION ZONES (side, y_min, y_max, z_min, z_max) for all 5 Night-City Billboards/Banners:
    # BBCanyonShibuyaL, BBCanyonShinjukuR, TkyMVKanjiBanner, TkyMVCalendarFacade, BBCanyonCrown
    CITY_HERO_EXCLUSION_ZONES = (
        (-1, 45.31, 51.08, 3.73,  7.75),  # BBCanyonShibuyaL
        ( 1, 55.71, 61.48, 3.63,  7.65),  # BBCanyonShinjukuR
        (-1, 58.55, 62.46, 4.99,  8.91),  # TkyMVKanjiBanner
        ( 1, 65.65, 69.56, 4.64, 10.46),  # TkyMVCalendarFacade
        (-1, 78.45, 83.94, 6.31, 10.17),  # BBCanyonCrown
    )
    def _violates_hero_zone(sd, cy, cz, hy=0.20, hz=1.12, pad_y=1.45, pad_z=0.35):
        for h_sd, hy0, hy1, hz0, hz1 in CITY_HERO_EXCLUSION_ZONES:
            if int(sd) == h_sd:
                if (cy + hy > hy0 - pad_y) and (cy - hy < hy1 + pad_y) and (cz + hz > hz0 - pad_z) and (cz - hz < hz1 + pad_z):
                    return True
        return False

    # Pole Y positions strictly outside all 5 hero billboard/banner Y spans (>= 1.47m..2.82m Y-clearance!)
    # Realistic Tokyo street utility pole height (10.6m above asphalt Z=-11.5m -> top Z=-0.90m, wires Z=-2.40..-1.40m -> 100% BELOW lyrics/subtitles/billboards!)
    pole_ys = [34.0, 43.2, 53.2, 64.05, 72.5, 86.0]
    for py in pole_ys:
        for side in (-1.0, 1.0):
            px = side * 7.65
            add_seg(bm_pole, (px, py, -11.5), (px, py, -0.90), 0.12, segs=10)
            # Lower twin steel crossarms (Z=-1.75, -2.15 -> realistic 9.4-9.8m above asphalt!)
            for cz in (-1.75, -2.15):
                add_seg(bm_pole, (px - side * 0.95, py, cz), (px + side * 0.45, py, cz), 0.042, segs=6)
                for ox in (-0.82, -0.36, 0.28):
                    add_box(bm_ins, px + side * ox, py, cz + 0.08, 0.08, 0.08, 0.12)
            # Upper crossarm (Z=-1.40) for authentic Tokyo cross-street diagonal wires strictly below lyric sightlines!
            if py >= 53.0:
                add_seg(bm_pole, (px - side * 0.95, py, -1.40), (px + side * 0.45, py, -1.40), 0.042, segs=6)
                for ox in (-0.82, -0.36):
                    add_box(bm_ins, px + side * ox, py, -1.32, 0.08, 0.08, 0.12)
        # Authentic diagonal Tokyo powerlines strictly inside Z = -2.40m..-1.40m (9.1-10.1m above asphalt, 0% lyric intersection!)
        if py >= 53.0:
            dy_r = 1.2 if abs(py - 53.2) < 0.2 else (0.40 if abs(py - 64.05) < 0.2 else 2.2)
            dy_l = 2.2 if abs(py - 53.2) < 0.2 else (1.75 if abs(py - 64.05) < 0.2 else 2.5)
            add_catenary(bm_wcat, (-6.85, py, -1.40), ( 6.85, py + dy_r, -1.62), sag=0.52, rad=0.020)
            add_catenary(bm_wcat, ( 6.85, py, -1.40), (-6.85, py + dy_l, -1.65), sag=0.58, rad=0.018)
    # Longitudinal powerlines running cleanly along both canyon sidewalks at realistic street pole height (Z=-2.35..-1.68)
    for idx_p in range(len(pole_ys) - 1):
        y0, y1 = pole_ys[idx_p], pole_ys[idx_p + 1]
        for side in (-1.0, 1.0):
            for cz, ox in ((-1.68, -0.82), (-2.08, -0.36)):
                add_catenary(bm_wcat, (side * (7.65 + ox), y0, cz), (side * (7.65 + ox), y1, cz), sag=0.22, rad=0.018)

    for nm, bmx, mt in (("TkyUtilPoles", bm_pole, mat_pole), ("TkyPowerLines", bm_wcat, mat_wire), ("TkyInsulators", bm_ins, mat_ins)):
        m = bpy.data.meshes.new(nm); bmx.to_mesh(m); bmx.free(); set_smooth(m)
        o = bpy.data.objects.new(nm, m); o.data.materials.append(mt)
        link_obj(o, col); o.parent = root

    # 14 Illuminated 3D Japanese Vertical Neon Blade Signs strictly honoring CITY_HERO_EXCLUSION_ZONES & wire clearance!
    if tex_assets_dir:
        neon_dir = os.path.join(tex_assets_dir, "neon_signs")
        sign_files = sorted(glob.glob(os.path.join(neon_dir, "*.png")))
        if sign_files:
            sign_placements = [
                (-1, 35.8,  4.85, 0), ( 1, 36.2,  4.85, 1),
                (-1, 40.5,  0.45, 2), ( 1, 46.2,  4.95, 3),
                (-1, 48.2,  0.45, 4), ( 1, 50.4,  0.45, 5),
                (-1, 56.4,  0.45, 1), ( 1, 58.6,  0.45, 0),
                (-1, 62.8,  0.45, 3), ( 1, 63.1,  0.45, 2),
                (-1, 68.4,  4.95, 4), ( 1, 70.6,  0.45, 5),
                (-1, 76.2,  0.45, 0), ( 1, 77.5,  4.95, 1),
            ]
            for s_idx, (sd, sy, sz, fi) in enumerate(sign_placements):
                if _violates_hero_zone(sd, sy, sz):
                    continue
                sfp = sign_files[fi % len(sign_files)]
                sg = build_oled_frame(
                    f"TkyNeonSign_{s_idx}", col, w=0.72, h=2.16, depth=0.14, radius=0.04, bezel_pad=0.04,
                    image_path=sfp, bezel_color=(0.04, 0.05, 0.08, 1.0), bezel_rough=0.25, bezel_metal=0.85,
                    emission_strength=2.35
                )
                # Blade sign projects cleanly from building wall facing oncoming camera (-Y) with 0 mullion/wire clip!
                sg["root"].location = (sd * 7.28, sy, sz)
                sg["root"].rotation_euler = (0.0, 0.0, math.radians(-sd * 14.0))
                sg["root"].parent = root
        # Official MV Iconic Architectural Hairline Calendar Grid Facade (01-08, 02:12-02:16!) mounted flush on right canyon tower!
        cal_fp = os.path.join(tex_assets_dir, "mv_calendar_grid.png")
        if os.path.exists(cal_fp):
            cal_f = build_oled_frame(
                "TkyMVCalendarFacade", col, w=3.80, h=5.70, depth=0.12, radius=0.04, bezel_pad=0.06,
                image_path=cal_fp, bezel_color=(0.04, 0.08, 0.18, 1.0), bezel_rough=0.35, bezel_metal=0.78,
                emission_strength=0.78, physical_glass=True
            )
            cal_f["root"].location = (7.48, 67.6, 7.55)
            cal_f["root"].rotation_euler = (0.0, 0.0, math.radians(-83.0))
            cal_f["root"].parent = root
        # Official MV Kanji Crest Tower Banner on left canyon skyscraper (balances Calendar Facade with Yoru ni Kakeru identity!)
        kj_fp = os.path.join(tex_assets_dir, "mv_kanji_crest_4k.png")
        if os.path.exists(kj_fp):
            kj_f = build_oled_frame(
                "TkyMVKanjiBanner", col, w=3.80, h=3.80, depth=0.12, radius=0.04, bezel_pad=0.06,
                image_path=kj_fp, bezel_color=(0.04, 0.08, 0.18, 1.0), bezel_rough=0.35, bezel_metal=0.78,
                emission_strength=0.84, physical_glass=True
            )
            kj_f["root"].location = (-7.48, 60.5, 6.95)
            kj_f["root"].rotation_euler = (0.0, 0.0, math.radians(83.0))
            kj_f["root"].parent = root

    # High-Sky Translucent Nina Ai Satin Light Ribbons weaving cleanly ABOVE lyric corridor (Z = 6.8..10.2m -> 0% text/subtitle cut!)
    for rib_idx, (r_side, r_col, r_z0, r_amp, r_phase) in enumerate([
        (-1.0, (0.98, 0.34, 0.56, 1.0), 7.60, 0.42, 0.4),   # Coral-Pink Nina Ai sky ribbon (Left high)
        ( 1.0, (0.34, 0.88, 0.86, 1.0), 7.80, 0.42, 2.1),   # Cyan-Mint Nina Ai sky ribbon (Right high)
    ]):
        mat_rib = bpy.data.materials.new(f"TkyMVRibbonMat_{rib_idx}")
        mat_rib.use_nodes = True
        rnt = mat_rib.node_tree; rnt.nodes.clear()
        r_out = rnt.nodes.new("ShaderNodeOutputMaterial")
        r_tr  = rnt.nodes.new("ShaderNodeBsdfTransparent")
        r_em  = rnt.nodes.new("ShaderNodeEmission")
        r_em.inputs["Color"].default_value = r_col
        r_em.inputs["Strength"].default_value = 1.15
        r_mx  = rnt.nodes.new("ShaderNodeMixShader"); r_mx.inputs["Fac"].default_value = 0.16
        rnt.links.new(r_tr.outputs["BSDF"], r_mx.inputs[1])
        rnt.links.new(r_em.outputs["Emission"], r_mx.inputs[2])
        rnt.links.new(r_mx.outputs["Shader"], r_out.inputs["Surface"])

        bm_rb = bmesh.new()
        n_seg_r = 72
        prev_pair = None
        for si_r in range(n_seg_r + 1):
            ur = si_r / float(n_seg_r)
            ry = lerp(30.5, 84.0, ur)
            rx = r_side * (5.95 + 0.30 * math.sin(ur * math.tau * 2.0 + r_phase))
            rz = max(7.45, min(10.25, r_z0 + ur * 2.35 + r_amp * math.sin(ur * math.tau * 1.5 + r_phase)))
            rw = 0.13 * (0.65 + 0.35 * math.sin(ur * math.pi))
            v_lo = bm_rb.verts.new((rx, ry, rz - rw))
            v_hi = bm_rb.verts.new((rx + r_side * 0.05, ry, rz + rw))
            if prev_pair is not None:
                bm_rb.faces.new((prev_pair[0], v_lo, v_hi, prev_pair[1]))
            prev_pair = (v_lo, v_hi)
        bmesh.ops.recalc_face_normals(bm_rb, faces=bm_rb.faces)
        m_rb = bpy.data.meshes.new(f"TkyMVRibbonM_{rib_idx}"); bm_rb.to_mesh(m_rb); bm_rb.free(); set_smooth(m_rb)
        o_rb = bpy.data.objects.new(f"TkyMVRibbon_{rib_idx}", m_rb); o_rb.data.materials.append(mat_rib)
        o_rb.visible_shadow = False; o_rb.visible_diffuse = False
        link_obj(o_rb, col); o_rb.parent = root

    # Real CC0 Exterior Aircon Condenser Units mounted cleanly on actual row-0 tower cornices (0 wall/wire/hero clip!)
    def _ac_wall_xy(sd, target_y):
        cands = [t for t in row0_facades if t[0] == int(sd)]
        if not cands:
            return sd * 7.72, target_y
        best = min(cands, key=lambda t: 0.0 if (t[1] + 0.6 <= target_y <= t[2] - 0.6) else min(abs(target_y - t[1]), abs(target_y - t[2])))
        snapped_y = max(best[1] + 0.65, min(best[2] - 0.65, target_y))
        # Building concrete cornice inner edge is at face_x - 0.33; AC half-depth is ~0.22 -> mount cleanly at face_x - 0.58!
        return sd * (best[3] - 0.58), snapped_y

    m_ac_x, m_ac_y = _ac_wall_xy(-1, 36.0)
    master_ac = import_cc0_model(
        "MasterCanyonAC", os.path.join(mod_dir, "exterior_aircon_unit"), col,
        parent=root, location=(m_ac_x, m_ac_y, 0.20), rotation=(0.0, 0.0, math.radians(-90.0)),
        scale=1.15, pick_mesh_indices=[0]
    )
    if master_ac:
        for ac_i, (sd, ay, az) in enumerate([
            (1, 37.5, 1.4), (-1, 44.2, -2.2), (1, 46.8, -2.2), (-1, 52.0, 1.4),
            (1, 55.2, 0.2), (-1, 60.0, -2.2), (1, 65.5, 1.4), (-1, 69.5, 0.2),
        ]):
            ax_w, ay_w = _ac_wall_xy(sd, ay)
            clone_hierarchy_linked(
                master_ac, f"CanyonAC_{ac_i}", col, parent=root,
                location=(ax_w, ay_w, az),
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

    return root

# ---------------------------------------------------------------------------
# ZONE 3: HYPER-REALISTIC TOKYO SUNRISE ROOFTOP (REAL 3D WIRE CHAINLINK FENCE + SKYLINE!)
# ZERO broken opaque alpha slabs! ZERO rural green lake! Realistic matte-satin concrete!
# ---------------------------------------------------------------------------
def make_dawn_neighbor_mat(name="DawnNeighborGlassMat"):
    """Shared windowed architectural facade material for Rooftop neighbor towers (1:1 identical across Act I & Act II!)."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Metallic"].default_value = 0.24
    bsdf.inputs["Roughness"].default_value = 0.42
    bsdf.inputs["Coat Weight"].default_value = 0.28
    tc = nt.nodes.new("ShaderNodeTexCoord")
    br = nt.nodes.new("ShaderNodeTexBrick")
    br.offset = 0.0; br.squash = 1.0
    br.inputs["Scale"].default_value = 1.50
    br.inputs["Mortar Size"].default_value = 0.055
    br.inputs["Brick Width"].default_value = 0.72
    br.inputs["Row Height"].default_value = 0.36
    br.inputs["Color1"].default_value = (0.48, 0.40, 0.54, 1.0)
    br.inputs["Color2"].default_value = (0.62, 0.52, 0.64, 1.0)
    br.inputs["Mortar"].default_value = (0.28, 0.24, 0.34, 1.0)
    nt.links.new(tc.outputs["Object"], br.inputs["Vector"])
    nt.links.new(br.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Emission Color"].default_value = (0.78, 0.60, 0.70, 1.0)
    bsdf.inputs["Emission Strength"].default_value = 0.26
    return mat

# Shared Front-Left Low-Angle (~17 deg) Sunrise Direction & Procedural Dawn Sky Shader (1:1 identical across Act I & Act II!)
DAWN_SUN_TO_DIR = Vector((-0.39, 0.87, 0.292)).normalized()
DAWN_SUN_RAY_DIR = (-DAWN_SUN_TO_DIR).normalized()

def build_shared_world_sky_cam(wnt, w_tc, w_sep):
    """
    V25/V11 Shared Procedural Sky Camera Branch (0ms Cycles overhead, ZERO Volume Scatter blotches!):
    - Correct World ray-Z horizon-to-zenith range (-0.02..+0.48) so apricot->sakura->lavender->indigo gradient fills viewport!
    - Procedural Front-Left Low-Angle (~17 deg) Sunrise Corona Glow (wide atmospheric haze + soft golden sun core).
    - 2-Octave Perspective-Foreshortened Backlit Cloud Bands (cumulus bands + high cirrus wisps + sunlit gold rim).
    """
    sky_map = wnt.nodes.new("ShaderNodeMapRange")
    sky_map.clamp = True
    sky_map.inputs["From Min"].default_value = -0.02
    sky_map.inputs["From Max"].default_value = 0.48
    sky_map.inputs["To Min"].default_value = 0.0
    sky_map.inputs["To Max"].default_value = 1.0
    wnt.links.new(w_sep.outputs["Z"], sky_map.inputs["Value"])

    rmp_sky = wnt.nodes.new("ShaderNodeValToRGB")
    rmp_sky.color_ramp.interpolation = 'EASE'
    rmp_sky.color_ramp.elements[0].position = 0.00
    rmp_sky.color_ramp.elements[0].color = (1.00, 0.50, 0.44, 1.0)
    e_mid1 = rmp_sky.color_ramp.elements.new(0.28)
    e_mid1.color = (0.98, 0.56, 0.68, 1.0)
    e_mid2 = rmp_sky.color_ramp.elements.new(0.62)
    e_mid2.color = (0.56, 0.52, 0.84, 1.0)
    rmp_sky.color_ramp.elements[-1].position = 1.00
    rmp_sky.color_ramp.elements[-1].color = (0.14, 0.28, 0.68, 1.0)
    wnt.links.new(sky_map.outputs["Result"], rmp_sky.inputs["Fac"])

    sun_dot = wnt.nodes.new("ShaderNodeVectorMath")
    sun_dot.operation = 'DOT_PRODUCT'
    sun_dot.inputs[1].default_value = (DAWN_SUN_TO_DIR.x, DAWN_SUN_TO_DIR.y, DAWN_SUN_TO_DIR.z)
    wnt.links.new(w_tc.outputs["Generated"], sun_dot.inputs[0])

    sun_clamp = wnt.nodes.new("ShaderNodeClamp")
    sun_clamp.inputs["Min"].default_value = 0.0
    sun_clamp.inputs["Max"].default_value = 1.0
    wnt.links.new(sun_dot.outputs["Value"], sun_clamp.inputs["Value"])

    corona_u = wnt.nodes.new("ShaderNodeValue")
    corona_u.outputs[0].default_value = 0.0

    haze_pow = wnt.nodes.new("ShaderNodeMath"); haze_pow.operation = 'POWER'; haze_pow.inputs[1].default_value = 5.0
    wnt.links.new(sun_clamp.outputs["Result"], haze_pow.inputs[0])
    haze_fac = wnt.nodes.new("ShaderNodeMath"); haze_fac.operation = 'MULTIPLY'
    wnt.links.new(haze_pow.outputs["Value"], haze_fac.inputs[0])
    wnt.links.new(corona_u.outputs[0], haze_fac.inputs[1])
    haze_scl = wnt.nodes.new("ShaderNodeMath"); haze_scl.operation = 'MULTIPLY'; haze_scl.inputs[1].default_value = 0.42
    wnt.links.new(haze_fac.outputs["Value"], haze_scl.inputs[0])

    mix_haze = wnt.nodes.new("ShaderNodeMix"); mix_haze.data_type = 'RGBA'; mix_haze.blend_type = 'ADD'
    mix_haze.inputs[7].default_value = (1.00, 0.64, 0.40, 1.0)
    wnt.links.new(haze_scl.outputs["Value"], mix_haze.inputs[0])
    wnt.links.new(rmp_sky.outputs["Color"], mix_haze.inputs[6])

    core_pow = wnt.nodes.new("ShaderNodeMath"); core_pow.operation = 'POWER'; core_pow.inputs[1].default_value = 26.0
    wnt.links.new(sun_clamp.outputs["Result"], core_pow.inputs[0])
    core_fac = wnt.nodes.new("ShaderNodeMath"); core_fac.operation = 'MULTIPLY'
    wnt.links.new(core_pow.outputs["Value"], core_fac.inputs[0])
    wnt.links.new(corona_u.outputs[0], core_fac.inputs[1])
    core_scl = wnt.nodes.new("ShaderNodeMath"); core_scl.operation = 'MULTIPLY'; core_scl.inputs[1].default_value = 0.78
    wnt.links.new(core_fac.outputs["Value"], core_scl.inputs[0])

    mix_core = wnt.nodes.new("ShaderNodeMix"); mix_core.data_type = 'RGBA'; mix_core.blend_type = 'ADD'
    mix_core.inputs[7].default_value = (1.00, 0.88, 0.66, 1.0)
    wnt.links.new(core_scl.outputs["Value"], mix_core.inputs[0])
    wnt.links.new(mix_haze.outputs[2], mix_core.inputs[6])

    z_pos = wnt.nodes.new("ShaderNodeMath"); z_pos.operation = 'MAXIMUM'; z_pos.inputs[1].default_value = 0.0
    wnt.links.new(w_sep.outputs["Z"], z_pos.inputs[0])
    z_den = wnt.nodes.new("ShaderNodeMath"); z_den.operation = 'ADD'; z_den.inputs[1].default_value = 0.18
    wnt.links.new(z_pos.outputs["Value"], z_den.inputs[0])
    u_div = wnt.nodes.new("ShaderNodeMath"); u_div.operation = 'DIVIDE'
    v_div = wnt.nodes.new("ShaderNodeMath"); v_div.operation = 'DIVIDE'
    wnt.links.new(w_sep.outputs["X"], u_div.inputs[0]); wnt.links.new(z_den.outputs["Value"], u_div.inputs[1])
    wnt.links.new(w_sep.outputs["Y"], v_div.inputs[0]); wnt.links.new(z_den.outputs["Value"], v_div.inputs[1])
    cld_uv = wnt.nodes.new("ShaderNodeCombineXYZ")
    wnt.links.new(u_div.outputs["Value"], cld_uv.inputs["X"])
    wnt.links.new(v_div.outputs["Value"], cld_uv.inputs["Y"])

    c1_mp = wnt.nodes.new("ShaderNodeMapping")
    c1_mp.inputs["Scale"].default_value = (0.58, 0.34, 1.0)
    c1_mp.inputs["Location"].default_value = (1.4, -0.8, 0.0)
    wnt.links.new(cld_uv.outputs["Vector"], c1_mp.inputs["Vector"])
    c1_ns = wnt.nodes.new("ShaderNodeTexNoise")
    c1_ns.inputs["Scale"].default_value = 1.45
    c1_ns.inputs["Detail"].default_value = 5.0
    c1_ns.inputs["Roughness"].default_value = 0.58
    wnt.links.new(c1_mp.outputs["Vector"], c1_ns.inputs["Vector"])
    c1_rmp = wnt.nodes.new("ShaderNodeValToRGB")
    c1_rmp.color_ramp.elements[0].position = 0.48; c1_rmp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    c1_rmp.color_ramp.elements[1].position = 0.78; c1_rmp.color_ramp.elements[1].color = (0.68, 0.68, 0.68, 1.0)
    wnt.links.new(c1_ns.outputs["Fac"], c1_rmp.inputs["Fac"])

    c2_mp = wnt.nodes.new("ShaderNodeMapping")
    c2_mp.inputs["Scale"].default_value = (1.35, 0.72, 1.0)
    c2_mp.inputs["Location"].default_value = (-2.1, 1.3, 0.0)
    wnt.links.new(cld_uv.outputs["Vector"], c2_mp.inputs["Vector"])
    c2_ns = wnt.nodes.new("ShaderNodeTexNoise")
    c2_ns.inputs["Scale"].default_value = 2.60
    c2_ns.inputs["Detail"].default_value = 6.0
    c2_ns.inputs["Roughness"].default_value = 0.64
    wnt.links.new(c2_mp.outputs["Vector"], c2_ns.inputs["Vector"])
    c2_rmp = wnt.nodes.new("ShaderNodeValToRGB")
    c2_rmp.color_ramp.elements[0].position = 0.55; c2_rmp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    c2_rmp.color_ramp.elements[1].position = 0.84; c2_rmp.color_ramp.elements[1].color = (0.42, 0.42, 0.42, 1.0)
    wnt.links.new(c2_ns.outputs["Fac"], c2_rmp.inputs["Fac"])

    c_sum = wnt.nodes.new("ShaderNodeMath"); c_sum.operation = 'ADD'; c_sum.use_clamp = True
    wnt.links.new(c1_rmp.outputs["Color"], c_sum.inputs[0])
    wnt.links.new(c2_rmp.outputs["Color"], c_sum.inputs[1])

    alt_in = wnt.nodes.new("ShaderNodeMapRange"); alt_in.clamp = True
    alt_in.inputs["From Min"].default_value = 0.01
    alt_in.inputs["From Max"].default_value = 0.11
    alt_in.inputs["To Min"].default_value = 0.0
    alt_in.inputs["To Max"].default_value = 1.0
    wnt.links.new(w_sep.outputs["Z"], alt_in.inputs["Value"])

    cld_strength = wnt.nodes.new("ShaderNodeValue")
    cld_strength.outputs[0].default_value = 0.34
    c_m1 = wnt.nodes.new("ShaderNodeMath"); c_m1.operation = 'MULTIPLY'
    wnt.links.new(c_sum.outputs["Value"], c_m1.inputs[0])
    wnt.links.new(alt_in.outputs["Result"], c_m1.inputs[1])
    c_m2 = wnt.nodes.new("ShaderNodeMath"); c_m2.operation = 'MULTIPLY'; c_m2.use_clamp = True
    wnt.links.new(c_m1.outputs["Value"], c_m2.inputs[0])
    wnt.links.new(cld_strength.outputs[0], c_m2.inputs[1])

    rim_pow = wnt.nodes.new("ShaderNodeMath"); rim_pow.operation = 'POWER'; rim_pow.inputs[1].default_value = 2.6
    wnt.links.new(sun_clamp.outputs["Result"], rim_pow.inputs[0])
    rim_u = wnt.nodes.new("ShaderNodeMath"); rim_u.operation = 'MULTIPLY'
    wnt.links.new(rim_pow.outputs["Value"], rim_u.inputs[0])
    wnt.links.new(corona_u.outputs[0], rim_u.inputs[1])

    cld_tint_mix = wnt.nodes.new("ShaderNodeMix"); cld_tint_mix.data_type = 'RGBA'
    cld_tint_mix.inputs[6].default_value = (0.94, 0.72, 0.80, 1.0)
    cld_tint_mix.inputs[7].default_value = (1.00, 0.88, 0.72, 1.0)
    wnt.links.new(rim_u.outputs["Value"], cld_tint_mix.inputs[0])

    cld_mix = wnt.nodes.new("ShaderNodeMix"); cld_mix.data_type = 'RGBA'
    wnt.links.new(c_m2.outputs["Value"], cld_mix.inputs[0])
    wnt.links.new(mix_core.outputs[2], cld_mix.inputs[6])
    wnt.links.new(cld_tint_mix.outputs[2], cld_mix.inputs[7])

    bg_cam = wnt.nodes.new("ShaderNodeBackground")
    bg_cam.inputs["Strength"].default_value = 1.32
    wnt.links.new(cld_mix.outputs[2], bg_cam.inputs["Color"])

    return {
        "rmp_sky": rmp_sky,
        "corona_u": corona_u,
        "cld_strength": cld_strength,
        "cld_tint_mix": cld_tint_mix,
        "cld_mix": cld_mix,
        "bg_cam": bg_cam,
    }

def update_shared_world_sky_cam(sky_nodes, c0, c1, c2, c3, cloud_body, cloud_rim, cloud_str, corona_fac, bg_strength):
    """Updates shared procedural world sky identically in Act I & Act II (exact pixel-match at 22.20s seam!)."""
    els = sky_nodes["rmp_sky"].color_ramp.elements
    els[0].color = (c0[0], c0[1], c0[2], 1.0)
    els[1].color = (c1[0], c1[1], c1[2], 1.0)
    els[2].color = (c2[0], c2[1], c2[2], 1.0)
    els[3].color = (c3[0], c3[1], c3[2], 1.0)
    sky_nodes["cld_tint_mix"].inputs[6].default_value = (cloud_body[0], cloud_body[1], cloud_body[2], 1.0)
    sky_nodes["cld_tint_mix"].inputs[7].default_value = (cloud_rim[0], cloud_rim[1], cloud_rim[2], 1.0)
    sky_nodes["cld_strength"].outputs[0].default_value = float(cloud_str)
    sky_nodes["corona_u"].outputs[0].default_value = float(corona_fac)
    sky_nodes["bg_cam"].inputs["Strength"].default_value = float(bg_strength)

def build_hyperreal_dawn_rooftop(col, cc0_dir, tex_assets_dir=None, y_center=100.0,
                                 support_tower_h=0.0, horizon_min_y_off=24.0, horizon_z_base=-12.5):
    root = bpy.data.objects.new("Zone3_HyperDawn_Root", None)
    link_obj(root, col)
    tex_dir = os.path.join(cc0_dir, "textures")
    rng = random.Random(20200511)

    # V25 BALANCED SAKURA DAWN CONCRETE (rich mauve-lavender shadows + sunlit blush highlights, ZERO washed-out blowout!)
    mat_deck = make_cc0_pbr_mat(
        "DawnConcreteDeck", os.path.join(tex_dir, "concrete_floor_worn_001"),
        scale=(0.32, 0.32, 0.32), tint=(0.96, 0.80, 0.86, 1.0), tint_fac=0.70,
        rough_mult=0.88, rough_add=0.18, normal_str=1.22, coat=0.05, coat_rough=0.42, val_boost=1.24
    )
    mat_steel = make_pbr_mat("DawnGalvSteel", (0.78, 0.75, 0.80, 1.0), metallic=0.84, roughness=0.28, coat=0.18)
    mat_wire  = make_pbr_mat("DawnChainWire", (0.84, 0.80, 0.85, 1.0), metallic=0.88, roughness=0.24, coat=0.28)
    # Atmospheric dawn skyline silhouette shader harmonized in rose-lavender sunrise mist + subtle lower horizon fog!
    mat_sil = bpy.data.materials.new("DawnSkylineSil")
    mat_sil.use_nodes = True
    ds_nt = mat_sil.node_tree
    ds_bsdf = ds_nt.nodes["Principled BSDF"]
    ds_bsdf.inputs["Metallic"].default_value = 0.12
    ds_bsdf.inputs["Roughness"].default_value = 0.70
    ds_tc = ds_nt.nodes.new("ShaderNodeTexCoord")
    ds_br = ds_nt.nodes.new("ShaderNodeTexBrick")
    ds_br.offset = 0.0; ds_br.inputs["Scale"].default_value = 1.6
    ds_br.inputs["Mortar Size"].default_value = 0.05
    ds_br.inputs["Brick Width"].default_value = 0.8; ds_br.inputs["Row Height"].default_value = 0.42
    ds_br.inputs["Color1"].default_value = (0.50, 0.40, 0.56, 1.0)
    ds_br.inputs["Color2"].default_value = (0.60, 0.48, 0.64, 1.0)
    ds_br.inputs["Mortar"].default_value = (0.42, 0.34, 0.48, 1.0)
    ds_sep = ds_nt.nodes.new("ShaderNodeSeparateXYZ")
    ds_fog_map = ds_nt.nodes.new("ShaderNodeMapRange"); ds_fog_map.clamp = True
    ds_fog_map.inputs["From Min"].default_value = -26.0
    ds_fog_map.inputs["From Max"].default_value = -6.0
    ds_fog_map.inputs["To Min"].default_value = 0.48
    ds_fog_map.inputs["To Max"].default_value = 0.0
    ds_fog_mix = ds_nt.nodes.new("ShaderNodeMix"); ds_fog_mix.data_type = 'RGBA'
    ds_fog_mix.inputs[7].default_value = (0.14, 0.12, 0.24, 1.0)
    ds_nt.links.new(ds_tc.outputs["Object"], ds_br.inputs["Vector"])
    ds_nt.links.new(ds_tc.outputs["Object"], ds_sep.inputs["Vector"])
    ds_nt.links.new(ds_sep.outputs["Z"], ds_fog_map.inputs["Value"])
    ds_nt.links.new(ds_fog_map.outputs["Result"], ds_fog_mix.inputs[0])
    ds_nt.links.new(ds_br.outputs["Color"], ds_fog_mix.inputs[6])
    ds_nt.links.new(ds_fog_mix.outputs[2], ds_bsdf.inputs["Base Color"])
    ds_bsdf.inputs["Emission Color"].default_value = (0.82, 0.60, 0.72, 1.0)
    ds_bsdf.inputs["Emission Strength"].default_value = 0.36

    if support_tower_h > 0.5:
        # Solid 0.85m-thick architectural DawnDeck slab flush with tower footprint (X[-18..+18], Y[94..112], top Z=-0.85 -> ZERO black overhanging underside!)
        bm_d = bmesh.new(); bmesh.ops.create_cube(bm_d, size=1.0)
        for v in bm_d.verts:
            v.co.x *= 36.0; v.co.y *= 18.0; v.co.z *= 0.85
        bmesh.ops.recalc_face_normals(bm_d, faces=bm_d.faces)
        m_d = bpy.data.meshes.new("DawnDeckM"); bm_d.to_mesh(m_d); bm_d.free()
        o_d = bpy.data.objects.new("DawnDeck", m_d)
        o_d.location = (0.0, y_center + 3.0, -0.85 - 0.425)
        o_d.data.materials.append(mat_deck)
        link_obj(o_d, col); o_d.parent = root

        # Low south edge parapet + galvanized metal coping framing south skyline edge cleanly at Y=94.23m
        bm_sp_d = bmesh.new(); bmesh.ops.create_cube(bm_sp_d, size=1.0)
        for v in bm_sp_d.verts:
            v.co.x *= 36.0; v.co.y *= 0.46; v.co.z *= 0.58
        m_sp_d = bpy.data.meshes.new("DawnSouthParapetM"); bm_sp_d.to_mesh(m_sp_d); bm_sp_d.free()
        o_sp_d = bpy.data.objects.new("DawnSouthParapet", m_sp_d)
        o_sp_d.location = (0.0, y_center - 5.77, -0.56)
        o_sp_d.data.materials.append(mat_deck)
        link_obj(o_sp_d, col); o_sp_d.parent = root

        bm_spc = bmesh.new(); bmesh.ops.create_cube(bm_spc, size=1.0)
        for v in bm_spc.verts:
            v.co.x *= 36.10; v.co.y *= 0.54; v.co.z *= 0.05
        m_spc = bpy.data.meshes.new("DawnSouthParapetCopingM"); bm_spc.to_mesh(m_spc); bm_spc.free()
        o_spc = bpy.data.objects.new("DawnSouthParapetCoping", m_spc)
        o_spc.location = (0.0, y_center - 5.77, -0.245)
        o_spc.data.materials.append(mat_steel)
        link_obj(o_spc, col); o_spc.parent = root

        # V26/V12 OPSI 1: UNIFIED GROUNDED 3-TIER TOKYO HIGH-RISE TOWER (1:1 identical across Act I & Act II!)
        # Replaces hollow DawnSkybridge with a solid residential/office skyscraper grounded deep to Z_world <= -15.0m:
        #   - Tier 1 (Z_loc -44.50..-25.50 / Z_world -15..+4m): Full-width T-junction street podium, colonnade & canopy
        #   - Tier 2 (Z_loc -25.50..-5.50  / Z_world +4..+24m): Asymmetric stepped tower shaft (right setback 1.6m),
        #             3D concrete balcony slabs every 3.2m, steel handrails, vertical mullions, balcony AC units,
        #             dark curtain glass, and selectively lit windows (L02b band strictly dimmed em <= 0.20!)
        #   - Tier 3 (Z_loc -5.50..-1.70   / Z_world +24..+27.8m): Full-width mechanical louver crown flush under DawnDeck!
        # Strictly Y >= 93.60m -> >= 2.10m clear of FPV exterior facade climb lane (Y <= 91.50m until Z >= 30.2m)!
        mat_tw_conc = make_cc0_pbr_mat(
            "DawnTokyoTowerConcMat", os.path.join(tex_dir, "concrete_floor_worn_001"),
            scale=(0.24, 0.24, 0.24), tint=(0.030, 0.056, 0.132, 1.0), tint_fac=0.92,
            rough_mult=0.78, rough_add=0.14, normal_str=1.05, coat=0.12, val_boost=1.08
        )
        mat_tw_stl = make_pbr_mat("DawnTowerSteelMat", (0.045, 0.062, 0.112, 1.0), metallic=0.84, roughness=0.26, coat=0.25)
        mat_tw_gl  = make_pbr_mat("DawnTowerGlassMat", (0.012, 0.032, 0.095, 1.0), metallic=0.32, roughness=0.07, coat=0.95,
                                  emission=(0.018, 0.044, 0.115, 1.0), emission_str=0.07)
        mat_tw_ac  = make_pbr_mat("DawnTowerACMat", (0.28, 0.30, 0.38, 1.0), metallic=0.35, roughness=0.46, coat=0.10)
        # L02b sightline window band strictly <= 0.25 emission (0.18) so Night City lyrics keep razor-sharp legibility!
        mat_tw_wdim = make_pbr_mat("DawnTowerWinDimMat", (0.16, 0.28, 0.50, 1.0), 0.0, 0.25, 0.0,
                                   emission=(0.14, 0.26, 0.48, 1.0), emission_str=0.18)
        mat_tw_wsak = make_pbr_mat("DawnTowerWinSakuraMat", (0.96, 0.48, 0.64, 1.0), 0.0, 0.25, 0.0,
                                   emission=(0.94, 0.44, 0.60, 1.0), emission_str=0.68)
        mat_tw_wice = make_pbr_mat("DawnTowerWinIceMat", (0.48, 0.78, 0.98, 1.0), 0.0, 0.25, 0.0,
                                   emission=(0.44, 0.74, 0.96, 1.0), emission_str=0.60)
        mat_tw_lob  = make_pbr_mat("DawnTowerLobbyGlowMat", (0.86, 0.56, 0.68, 1.0), 0.0, 0.20, 0.0,
                                   emission=(0.82, 0.50, 0.64, 1.0), emission_str=0.32)
        mat_tw_tc   = make_pbr_mat("DawnTowerCyanTrim", (0.30, 0.82, 0.98, 1.0), 0.0, 0.22, 0.0,
                                   emission=(0.30, 0.82, 0.98, 1.0), emission_str=0.36)
        mat_tw_ts   = make_pbr_mat("DawnTowerSakuraTrim", (0.98, 0.46, 0.66, 1.0), 0.0, 0.22, 0.0,
                                   emission=(0.98, 0.46, 0.66, 1.0), emission_str=0.34)

        def _tw_box(bmx, cx, cy, cz, sx, sy, sz):
            r = bmesh.ops.create_cube(bmx, size=1.0)
            for v in r["verts"]:
                v.co.x = v.co.x * sx + cx
                v.co.y = v.co.y * sy + cy
                v.co.z = v.co.z * sz + cz

        bm_tw_body = bmesh.new()
        bm_tw_balc = bmesh.new()
        bm_tw_stl  = bmesh.new()
        bm_tw_gl   = bmesh.new()
        bm_tw_ac   = bmesh.new()
        bm_tw_wdim = bmesh.new()
        bm_tw_wsak = bmesh.new()
        bm_tw_wice = bmesh.new()
        bm_tw_lob  = bmesh.new()
        bm_tw_louv = bmesh.new()
        bm_tw_tc   = bmesh.new()
        bm_tw_ts   = bmesh.new()

        z_bot_loc = min(-44.50, -1.70 - max(42.8, float(support_tower_h)))  # Z_world <= -15.0m grounded deep!
        z_t1_top  = -25.50  # Z_world = +4.0m
        z_t2_top  = -5.50   # Z_world = +24.0m
        z_t3_top  = -1.70   # Z_world = +27.8m (flush under DawnDeck slab!)
        y_sf_main = y_center - 5.80   # Y = 94.20m
        y_sf_set  = y_center - 4.20   # Y = 95.80m (1.60m architectural setback on right wing!)
        y_back    = y_center + 11.80  # Y = 111.80m

        # Tier 1: Street-Level Commercial Podium & Recessed Glazed Lobby (Z_world -15..+4m)
        h_t1 = z_t1_top - z_bot_loc
        _tw_box(bm_tw_body, 0.0, 0.5 * (y_sf_main + 0.55 + y_back), z_bot_loc + h_t1 * 0.5, 36.0, y_back - (y_sf_main + 0.55), h_t1)
        _tw_box(bm_tw_gl,   0.0, y_sf_main + 0.48, -33.50, 28.0, 0.12, 13.0)
        _tw_box(bm_tw_lob,  0.0, y_sf_main + 0.52, -37.20, 24.0, 0.06, 5.2)
        for px_col in range(-16, 17, 4):
            _tw_box(bm_tw_body, float(px_col), y_sf_main + 0.25, z_bot_loc + h_t1 * 0.5, 0.72, 0.62, h_t1)
        # Cantilevered entrance steel canopy & podium belt cornice (strictly Y >= 93.62m)
        _tw_box(bm_tw_stl,  0.0, y_sf_main - 0.22, -34.20, 26.5, 0.72, 0.22)
        _tw_box(bm_tw_balc, 0.0, y_sf_main - 0.16, z_t1_top, 36.2, 0.68, 0.36)

        # Tier 2: Asymmetric Stepped Tokyo High-Rise Shaft (Z_world +4..+24m)
        h_t2 = z_t2_top - z_t1_top
        z_t2_mid = 0.5 * (z_t1_top + z_t2_top)
        # Main Left-Center Wing: X in [-18.0, +4.2], Y in [94.20, 111.80]
        _tw_box(bm_tw_body, -6.90, 0.5 * (y_sf_main + y_back), z_t2_mid, 22.20, y_back - y_sf_main, h_t2)
        _tw_box(bm_tw_gl,   -6.90, y_sf_main - 0.03, z_t2_mid, 21.20, 0.08, h_t2 - 0.6)
        # Recessed Right Setback Wing: X in [+4.2, +18.0], Y in [95.80, 111.80]
        _tw_box(bm_tw_body, 11.10, 0.5 * (y_sf_set + y_back), z_t2_mid, 13.80, y_back - y_sf_set, h_t2)
        _tw_box(bm_tw_gl,   11.10, y_sf_set - 0.03, z_t2_mid, 12.80, 0.08, h_t2 - 0.6)

        # 3D Concrete Balcony Slabs, Galvanized Steel Handrails, Balusters, AC Units & Selective Apartment Windows
        rng_tw = random.Random(20260426)
        flr_zs = [-22.30, -19.10, -15.90, -12.70, -9.50, -6.30]  # Z_world: +7.2, +10.4, +13.6, +16.8, +20.0, +23.2m
        for fi_tw, zf_l in enumerate(flr_zs):
            zw_flr = zf_l + 29.50
            # Main wing protruding balcony slab (Y = 93.64..94.24m -> 0% clip into Y <= 91.5m climb lane!)
            _tw_box(bm_tw_balc, -6.90, y_sf_main - 0.26, zf_l, 22.30, 0.58, 0.24)
            # Top & mid steel balcony handrail bars + vertical balusters
            _tw_box(bm_tw_stl, -6.90, y_sf_main - 0.52, zf_l + 0.94, 22.10, 0.055, 0.055)
            _tw_box(bm_tw_stl, -6.90, y_sf_main - 0.52, zf_l + 0.50, 22.10, 0.038, 0.038)
            for bx_p in range(-17, 5, 2):
                _tw_box(bm_tw_stl, float(bx_p) + 0.2, y_sf_main - 0.52, zf_l + 0.52, 0.045, 0.045, 0.86)
            # Setback right wing balcony slab & handrail (Y = 95.24..95.84m)
            _tw_box(bm_tw_balc, 11.10, y_sf_set - 0.26, zf_l, 13.80, 0.58, 0.24)
            _tw_box(bm_tw_stl,  11.10, y_sf_set - 0.52, zf_l + 0.94, 13.60, 0.055, 0.055)
            for bx_p in range(5, 18, 2):
                _tw_box(bm_tw_stl, float(bx_p) + 0.2, y_sf_set - 0.52, zf_l + 0.52, 0.045, 0.045, 0.86)

            # Balcony exterior AC condenser boxes tucked cleanly on balcony floors (Y >= 93.76m!)
            for ac_x_m in (-15.8, -10.4, -4.6, 1.8):
                if (fi_tw + int(abs(ac_x_m))) % 2 == 0:
                    _tw_box(bm_tw_ac, ac_x_m, y_sf_main - 0.26, zf_l + 0.40, 0.72, 0.34, 0.56)
            for ac_x_s in (6.4, 12.2, 16.0):
                if (fi_tw + int(ac_x_s)) % 2 == 1:
                    _tw_box(bm_tw_ac, ac_x_s, y_sf_set - 0.26, zf_l + 0.40, 0.72, 0.34, 0.56)

            # Recessed apartment windows across main & setback wings (strictly dimmed in L02b sightline band!)
            for wx_m in (-15.4, -12.8, -10.2, -7.6, -5.0, -2.4, 0.2, 2.8):
                in_l02b_band = (zw_flr <= 11.5) and (abs(wx_m) <= 9.5)
                r_w = rng_tw.random()
                if in_l02b_band:
                    if r_w > 0.62:
                        _tw_box(bm_tw_wdim, wx_m, y_sf_main - 0.06, zf_l + 1.55, 1.65, 0.04, 1.65)
                else:
                    if r_w > 0.66:
                        _bm_t = bm_tw_wsak if (r_w > 0.84) else bm_tw_wice
                        _tw_box(_bm_t, wx_m, y_sf_main - 0.06, zf_l + 1.55, 1.65, 0.04, 1.65)
                    elif r_w > 0.42:
                        _tw_box(bm_tw_wdim, wx_m, y_sf_main - 0.06, zf_l + 1.55, 1.65, 0.04, 1.65)
            for wx_s in (5.8, 8.4, 11.0, 13.6, 16.2):
                in_l02b_band = (zw_flr <= 11.5) and (abs(wx_s) <= 9.5)
                r_w = rng_tw.random()
                if in_l02b_band:
                    if r_w > 0.65:
                        _tw_box(bm_tw_wdim, wx_s, y_sf_set - 0.06, zf_l + 1.55, 1.60, 0.04, 1.65)
                else:
                    if r_w > 0.64:
                        _bm_t = bm_tw_wice if (r_w > 0.82) else bm_tw_wsak
                        _tw_box(_bm_t, wx_s, y_sf_set - 0.06, zf_l + 1.55, 1.60, 0.04, 1.65)

        # Vertical Structural Concrete Fins & Curtain-Wall Mullions spanning Tier 2
        for mx_m in (-17.8, -14.1, -11.5, -8.9, -6.3, -3.7, -1.1, 1.5, 4.1):
            _tw_box(bm_tw_stl, mx_m, y_sf_main - 0.08, z_t2_mid, 0.16, 0.22, h_t2)
        for mx_s in (4.5, 7.1, 9.7, 12.3, 14.9, 17.6):
            _tw_box(bm_tw_stl, mx_s, y_sf_set - 0.08, z_t2_mid, 0.16, 0.22, h_t2)

        # Tier 3: Unified Full-Width Mechanical Penthouse Louver Crown & Cornice (Z_world +24..+27.8m -> flush into DawnDeck!)
        h_t3 = z_t3_top - z_t2_top
        z_t3_mid = 0.5 * (z_t2_top + z_t3_top)
        _tw_box(bm_tw_body, 0.0, 0.5 * (y_sf_main + y_back), z_t3_mid, 36.0, y_back - y_sf_main, h_t3)
        _tw_box(bm_tw_balc, 0.0, y_sf_main - 0.20, z_t2_top + 0.12, 36.2, 0.52, 0.26)
        _tw_box(bm_tw_balc, 0.0, y_sf_main - 0.22, z_t3_top - 0.14, 36.3, 0.56, 0.28)
        for lv_z in (-5.00, -4.45, -3.90, -3.35, -2.80, -2.25):
            _tw_box(bm_tw_louv, 0.0, y_sf_main - 0.08, lv_z, 34.8, 0.14, 0.14)
        for mx_c in range(-16, 17, 4):
            _tw_box(bm_tw_louv, float(mx_c), y_sf_main - 0.12, z_t3_mid, 0.18, 0.20, h_t3)
        # Restrained architectural crown edge accent lines (cyan lower crown + sakura upper parapet rim!)
        _tw_box(bm_tw_tc, 0.0, y_sf_main - 0.45, z_t2_top + 0.12, 35.4, 0.05, 0.06)
        _tw_box(bm_tw_ts, 0.0, y_sf_main - 0.48, z_t3_top - 0.14, 35.4, 0.05, 0.06)

        for nm_tw, bmx_tw, mt_tw in (
            ("DawnSupportTower",      bm_tw_body, mat_tw_conc),
            ("DawnTowerBalconies",    bm_tw_balc, mat_tw_conc),
            ("DawnTowerSteel",        bm_tw_stl,  mat_tw_stl),
            ("DawnTowerGlass",        bm_tw_gl,   mat_tw_gl),
            ("DawnTowerACUnits",      bm_tw_ac,   mat_tw_ac),
            ("DawnTowerWindowsDim",   bm_tw_wdim, mat_tw_wdim),
            ("DawnTowerWindowsSak",   bm_tw_wsak, mat_tw_wsak),
            ("DawnTowerWindowsIce",   bm_tw_wice, mat_tw_wice),
            ("DawnTowerLobbyGlow",    bm_tw_lob,  mat_tw_lob),
            ("DawnTowerCrownLouvers", bm_tw_louv, mat_tw_stl),
            ("DawnTowerTrimC",        bm_tw_tc,   mat_tw_tc),
            ("DawnTowerTrimS",        bm_tw_ts,   mat_tw_ts),
        ):
            if len(bmx_tw.verts) == 0:
                bmx_tw.free()
                continue
            bmesh.ops.recalc_face_normals(bmx_tw, faces=bmx_tw.faces)
            m_tw = bpy.data.meshes.new(nm_tw + "M"); bmx_tw.to_mesh(m_tw); bmx_tw.free()
            o_tw = bpy.data.objects.new(nm_tw, m_tw); o_tw.data.materials.append(mt_tw)
            link_obj(o_tw, col); o_tw.parent = root
    else:
        bm_d = bmesh.new(); bmesh.ops.create_grid(bm_d, x_segments=1, y_segments=1, size=1.0)
        m_d = bpy.data.meshes.new("DawnDeckM"); bm_d.to_mesh(m_d); bm_d.free()
        o_d = bpy.data.objects.new("DawnDeck", m_d)
        o_d.location = (0.0, y_center + 2.0, -0.85)
        o_d.scale = (30.0, 22.0, 1.0)
        o_d.data.materials.append(mat_deck)
        link_obj(o_d, col); o_d.parent = root

    # Concrete rooftop parapet wall + metal coping along edge (matched cleanly to deck width when elevated!)
    y_edge = y_center + 11.8
    par_w = 36.0 if support_tower_h > 0.5 else 48.0
    bm_p = bmesh.new(); bmesh.ops.create_cube(bm_p, size=1.0)
    for v in bm_p.verts:
        v.co.x *= par_w; v.co.y *= 0.48; v.co.z *= 0.62
    mp = bpy.data.meshes.new("DawnParapetM"); bm_p.to_mesh(mp); bm_p.free()
    op = bpy.data.objects.new("DawnParapet", mp)
    op.location = (0.0, y_edge, -0.54)
    op.data.materials.append(mat_deck)
    link_obj(op, col); op.parent = root

    # 100% REAL PHYSICAL 3D SEAMLESS EDGE-TO-EDGE GALVANIZED STEEL CHAINLINK FENCE!
    # Built as real thin 3D steel wire geometry (genuinely see-through, catches sunlit dawn speculars!)
    bm_post = bmesh.new()
    bm_wire = bmesh.new()
    f_x0, f_x1 = (-17.6, 17.6) if support_tower_h > 0.5 else (-22.0, 22.0)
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
            add_bar(bm_wire, (xA, y_edge, zA), (xB, y_edge, zB), 0.0055)
        # Diagonal \
        xC, zC = x_cur, f_z1
        xD, zD = x_cur + fh, f_z0
        if xC < f_x0:
            zC -= (f_x0 - xC); xC = f_x0
        if xD > f_x1:
            zD += (xD - f_x1); xD = f_x1
        if xD > xC + 0.02:
            add_bar(bm_wire, (xC, y_edge, zC), (xD, y_edge, zD), 0.0055)
        x_cur += step_w

    m_post = bpy.data.meshes.new("DawnFencePostsM"); bm_post.to_mesh(m_post); bm_post.free(); set_smooth(m_post)
    o_post = bpy.data.objects.new("DawnFencePosts", m_post); o_post.data.materials.append(mat_steel)
    link_obj(o_post, col); o_post.parent = root

    m_wire = bpy.data.meshes.new("DawnFenceWiresM"); bm_wire.to_mesh(m_wire); bm_wire.free()
    o_wire = bpy.data.objects.new("DawnFenceWires", m_wire); o_wire.data.materials.append(mat_wire)
    link_obj(o_wire, col); o_wire.parent = root

    # V25b Panoramic 2-Row Curved Tokyo Skyline (X=-126..+126m, grounded deep to Z_loc=-320m -> Z_world=-290.5m,
    # 100% below camera frustum bottom across 24.40..25.20s Oculus plunge; center basin kept cleanly below L03/L04 lyrics!)
    hz_base = min(float(horizon_z_base), -320.0) if support_tower_h > 0.5 else float(horizon_z_base)
    bm_sk = bmesh.new()
    def add_sil(cx, cy, cz, sx, sy, sz):
        r = bmesh.ops.create_cube(bm_sk, size=1.0)
        for v in r["verts"]:
            v.co.x = v.co.x * sx + cx; v.co.y = v.co.y * sy + cy; v.co.z = v.co.z * sz + cz

    for sx in range(-124, 127, 4):
        ax = abs(sx)
        bw = rng.uniform(2.8, 5.2) if ax > 24 else rng.uniform(2.0, 3.8)
        if ax > 56:
            bh = rng.uniform(10.5, 17.8)
        elif ax > 22:
            bh = rng.uniform(8.2, 14.2)
        else:
            bh = rng.uniform(5.2, 9.0)
        sy_arc = 0.0014 * (sx * sx)
        sy = y_edge + horizon_min_y_off + sy_arc + rng.uniform(0.0, 16.0)
        zt = -12.5 + bh
        h_full = max(2.0, zt - hz_base)
        cx_j = sx + rng.uniform(-0.8, 0.8)
        add_sil(cx_j, sy, hz_base + h_full * 0.5, bw, 4.2, h_full)
        if rng.random() > 0.35:
            add_sil(cx_j, sy, zt + 0.85, bw * 0.62, 2.8, 1.7)
        if ax > 26 and rng.random() > 0.62:
            add_sil(cx_j + rng.uniform(-0.4, 0.4), sy, zt + 2.35, bw * 0.30, 1.8, 1.6)
    for sx in range(-132, 135, 7):
        ax = abs(sx)
        bw = rng.uniform(4.2, 7.2)
        bh = rng.uniform(9.0, 15.8) if ax > 26 else rng.uniform(6.0, 10.0)
        sy_arc = 0.0016 * (sx * sx)
        sy = y_edge + horizon_min_y_off + 19.0 + sy_arc + rng.uniform(0.0, 14.0)
        zt = -12.5 + bh
        h_full = max(2.0, zt - hz_base)
        add_sil(sx + rng.uniform(-1.2, 1.2), sy, hz_base + h_full * 0.5, bw, 5.2, h_full)
    m_sk = bpy.data.meshes.new("DawnTokyoHorizonM"); bm_sk.to_mesh(m_sk); bm_sk.free()
    o_sk = bpy.data.objects.new("DawnTokyoHorizon", m_sk); o_sk.data.materials.append(mat_sil)
    link_obj(o_sk, col); o_sk.parent = root

    # --- V25 BALANCED PASTEL DAWN ROOFTOP ARCHITECTURE (MAUVE-LAVENDER SHADOW DETAIL, ZERO BLOWOUT!) ---
    mod_dir = os.path.join(cc0_dir, "models")
    mat_bulk = make_cc0_pbr_mat(
        "DawnBulkheadConc", os.path.join(tex_dir, "concrete_floor_worn_001"),
        scale=(0.45, 0.45, 0.45), tint=(0.98, 0.78, 0.86, 1.0), tint_fac=0.74,
        rough_mult=0.88, rough_add=0.16, normal_str=1.12, val_boost=1.52
    )
    mat_tank = make_cc0_pbr_mat(
        "DawnWaterTankWeath", os.path.join(tex_dir, "concrete_floor_worn_001"),
        scale=(0.60, 0.60, 0.60), tint=(0.98, 0.84, 0.90, 1.0), tint_fac=0.76,
        rough_mult=0.52, rough_add=0.16, normal_str=0.40, coat=0.22, coat_rough=0.24, val_boost=1.58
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
    dj_yc = (y_center + 3.0) if support_tower_h > 0.5 else (y_center + 4.5)
    dj_yl = 15.6 if support_tower_h > 0.5 else 16.0
    for gx in range(-12, 13, 3):
        rbox(f"DeckJointX_{gx}", (float(gx), dj_yc, -0.846), (0.035, dj_yl, 0.008), mat_seam)
    for gy in (y_center + 1.0, y_center + 4.6, y_center + 8.2):
        rbox(f"DeckJointY_{int(gy)}", (0.0, gy, -0.846), (26.0, 0.035, 0.008), mat_seam)
    rbox("ParapetCoping", (0.0, y_edge, -0.215), (par_w, 0.56, 0.05), mat_steel, bev=0.008)
    for cx_j in range(-15 if support_tower_h > 0.5 else -18, (16 if support_tower_h > 0.5 else 19), 3):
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
                               location=( 2.45, y_edge - 2.65, -0.85), rotation=(0.0, 0.0, math.radians(-18.0)), scale=1.12)

    # 4. Authentic Japanese Rooftop Mechanical Details (ZERO random park bench! Galvanized exhaust hood, conduit tray & antenna mast!)
    # Low-profile roof exhaust stack + steel cable conduit neatly routed along parapet base (clean 0.30m gap, 0 overlap!)
    rbox("RoofCableTrayL", (-2.75, y_edge - 0.55, -0.78), (8.3, 0.22, 0.12), mat_steel, bev=0.01)
    rbox("RoofCableTrayR", ( 4.25, y_edge - 0.55, -0.78), (5.1, 0.22, 0.12), mat_steel, bev=0.01)
    # Galvanized rooftop exhaust ventilator hood & turbine stack beside stairwell bulkhead
    rbox("RoofVentCurb",   (bh_x - 3.05, bh_y + 1.35, -0.58), (0.95, 0.95, 0.54), mat_bulk, bev=0.015)
    rbox("RoofVentHood",   (bh_x - 3.05, bh_y + 1.35, -0.16), (1.12, 1.12, 0.32), mat_steel, bev=0.02)
    rbox("RoofVentLouvre", (bh_x - 3.05, bh_y + 0.78, -0.24), (0.86, 0.04, 0.20), mat_darkm)
    # Slender Tokyo UHF/TV antenna mast mounted cleanly on far-south-right bulkhead roof edge (100% CLEAR of bb_roof_right!)
    bm_ant = bmesh.new()
    ax_m, ay_m = bh_x + 1.85, bh_y - 1.85
    add_bar(bm_ant, (ax_m, ay_m, 2.50), (ax_m, ay_m, 4.95), 0.024)
    add_bar(bm_ant, (ax_m - 0.48, ay_m, 4.55), (ax_m + 0.48, ay_m, 4.55), 0.012)
    add_bar(bm_ant, (ax_m - 0.36, ay_m, 4.20), (ax_m + 0.36, ay_m, 4.20), 0.012)
    add_bar(bm_ant, (ax_m, ay_m - 0.42, 4.38), (ax_m, ay_m + 0.42, 4.38), 0.012)
    m_ant = bpy.data.meshes.new("RoofAntennaM"); bm_ant.to_mesh(m_ant); bm_ant.free(); set_smooth(m_ant)
    o_ant = bpy.data.objects.new("RoofAntenna", m_ant); o_ant.data.materials.append(mat_steel)
    link_obj(o_ant, col); o_ant.parent = root

    # Romantic Mauve-Lavender Dawn Sky Bounce Fill (260W: preserves crisp shadow modeling with soft lavender detail against 17-deg backlight!)
    ld_db = bpy.data.lights.new("DawnSkyBounce", type='AREA')
    ld_db.shape = 'RECTANGLE'; ld_db.size = 24.0; ld_db.size_y = 14.0
    ld_db.energy = 260.0; ld_db.color = (0.68, 0.58, 0.88)
    ld_db.use_shadow = False
    lo_db = bpy.data.objects.new("DawnSkyBounce", ld_db)
    lo_db.location = (-2.0, y_center - 4.0, 9.5)
    lo_db.rotation_euler = (math.radians(52.0), math.radians(-12.0), 0.0)
    lo_db.visible_camera = False; lo_db.visible_glossy = False
    link_obj(lo_db, col); lo_db.parent = root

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
                             create_3d_sub=True, add_soft_scrim=False, center_sub_to_bbox=False,
                             cast_world_shadow=True, line_break_words=None, line_gap_mult=1.22):
    """
    V8 / V20 RAZOR-READABLE & 100% MANIFOLD-CLEAN Dual-Material 3D Sculpted Typography:
    - Watertight 2D->3D border-edge extruder + EdgeSplit(38 deg) -> ZERO front cap glitches!
    - Supports affine italic_shear and opt-in multi-line editorial stacking (line_break_words).
    - Night scenes: crisp high-luminance front + DEEP DARK OBSIDIAN 3D sidewalls -> instant readability over Tokyo neon!
    - Dawn rooftop: deep velvet ink-navy / wine-crimson front + gleaming champagne-silver 3D sidewalls -> magazine clarity!
    """
    root = bpy.data.objects.new(f"Sculpt3D_{name}", None)
    link_obj(root, col)

    break_set = set(line_break_words) if line_break_words else set()
    line_groups = [[]]
    for w_idx, wd in enumerate(words_data):
        if w_idx > 0 and w_idx in break_set:
            line_groups.append([])
        line_groups[-1].append((w_idx, wd))

    n_lines = len(line_groups)
    char_layout = []
    max_line_w = 0.0
    for li, grp in enumerate(line_groups):
        line_str = ""
        line_meta = []
        for pos_in_l, (w_idx, wd) in enumerate(grp):
            txt = wd["text"]
            ws, we = wd["start"], wd["end"]
            n_ch = max(1, len(txt))
            w_dur = max(0.08, we - ws)
            for c_idx, ch in enumerate(txt):
                line_str += ch
                cs = ws + (c_idx / n_ch) * w_dur
                ce = ws + ((c_idx + 1) / n_ch) * w_dur
                line_meta.append((ch, cs, ce, w_idx, ws, we, c_idx, n_ch))
            if pos_in_l < len(grp) - 1:
                line_str += " "
                line_meta.append((" ", we, we, w_idx, ws, we, n_ch, n_ch))
        xs_l = measure_blender_char_offsets(line_str, font_obj, size, tracking=tracking, word_space=word_space)
        lw = xs_l[-1]
        max_line_w = max(max_line_w, lw)
        bz_l = (0.5 * (n_lines - 1) - li) * (size * line_gap_mult) if n_lines > 1 else 0.0
        for ci, meta in enumerate(line_meta):
            if meta[0] == " ":
                continue
            char_layout.append((meta, xs_l[ci] - lw * 0.5, (xs_l[ci] + xs_l[ci + 1]) * 0.5 - lw * 0.5, bz_l, li))

    total_w = max_line_w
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
    mr_s.inputs["To Min"].default_value = max(0.06, side_rough - 0.04)
    mr_s.inputs["To Max"].default_value = min(0.45, side_rough + 0.08)
    nt_s.links.new(ns_s.outputs["Fac"], mr_s.inputs["Value"])
    nt_s.links.new(mr_s.outputs["Result"], bsdf_s.inputs["Roughness"])
    bsdf_s.inputs["Metallic"].default_value = side_metallic
    bsdf_s.inputs["Coat Weight"].default_value = 0.75
    bsdf_s.inputs["Coat Roughness"].default_value = 0.08

    char_entries = []
    for i, ((ch, cs, ce, w_idx, ws, we, c_idx, w_len), x_left, x_mid, bz_l, li_l) in enumerate(char_layout):
        x_norm = x_mid / max(0.05, total_w * 0.5)

        cv = bpy.data.curves.new(f"_TmpC_{name}_{i}", type='FONT')
        cv.body = ch
        cv.font = font_obj
        cv.size = size
        cv.shear = italic_shear
        cv.align_x = 'LEFT'
        cv.align_y = 'BOTTOM_BASELINE'
        cv.extrude = 0.0
        cv.bevel_depth = 0.0
        cv.resolution_u = 16

        tmp_o = bpy.data.objects.new(f"_TmpC_{name}_{i}", cv)
        col.objects.link(tmp_o)
        dg.update()
        mesh = bpy.data.meshes.new_from_object(tmp_o.evaluated_get(dg))
        bpy.data.objects.remove(tmp_o, do_unlink=True)
        bpy.data.curves.remove(cv, do_unlink=True)

        bm_c = bmesh.new()
        bm_c.from_mesh(mesh)
        bmesh.ops.remove_doubles(bm_c, verts=bm_c.verts, dist=0.00015)
        for v in bm_c.verts:
            v.co.z = extrude
        for fc in bm_c.faces:
            fc.material_index = 0
            fc.smooth = False
            if fc.normal.z < 0:
                fc.normal_flip()
        border_edges = [e for e in bm_c.edges if len(e.link_faces) == 1]
        ret = bmesh.ops.extrude_edge_only(bm_c, edges=border_edges)
        ext_verts = [g for g in ret["geom"] if isinstance(g, bmesh.types.BMVert)]
        ext_faces = [g for g in ret["geom"] if isinstance(g, bmesh.types.BMFace)]
        for v in ext_verts:
            v.co.z = -extrude
        for fc in ext_faces:
            fc.material_index = 1
            fc.smooth = True
        # Spike-proof physical 3D metallic micro-chamfer bevel along front contour (clamp_overlap=True -> ZERO spikes!)
        front_edges = [e for e in bm_c.edges if all(abs(v.co.z - extrude) < 0.001 for v in e.verts) and len(e.link_faces) == 2]
        if front_edges:
            bev_off = min(0.006, size * 0.0075)
            bmesh.ops.bevel(bm_c, geom=front_edges, offset=bev_off, segments=2, affect='EDGES', clamp_overlap=True, profile=0.5)
        # Watertight back cap welded cleanly to extruded border vertices
        bm_back = bmesh.new()
        bm_back.from_mesh(mesh)
        bmesh.ops.remove_doubles(bm_back, verts=bm_back.verts, dist=0.00015)
        for v in bm_back.verts:
            v.co.z = -extrude
        for fc in bm_back.faces:
            fc.material_index = 1
            fc.smooth = False
            fc.normal_flip()
        m_tmp = bpy.data.meshes.new(f"_TmpB_{name}_{i}")
        bm_back.to_mesh(m_tmp); bm_back.free()
        bm_c.from_mesh(m_tmp)
        bpy.data.meshes.remove(m_tmp)
        bmesh.ops.remove_doubles(bm_c, verts=bm_c.verts, dist=0.00015)
        bmesh.ops.recalc_face_normals(bm_c, faces=bm_c.faces)
        bm_c.normal_update()
        # Lock exact material slots: flat front porcelain face (cz > extrude - 0.0012) = Slot 0; chamfer bevel + deep 3D sides = Slot 1 (Brushed Metal!)
        for fc in bm_c.faces:
            cz = fc.calc_center_median().z
            if cz > extrude - 0.0012:
                fc.material_index = 0
                fc.smooth = False
            else:
                fc.material_index = 1
                fc.smooth = (abs(cz) < extrude * 0.96)
        bm_c.to_mesh(mesh); bm_c.free()
        mesh.update()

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
        ao_rmp.color_ramp.elements[0].position = 0.15
        ao_rmp.color_ramp.elements[0].color = (0.30, 0.26, 0.32, 1.0) if id_dark else (0.24, 0.26, 0.34, 1.0)
        ao_rmp.color_ramp.elements[1].position = 0.90
        ao_rmp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
        nt_f.links.new(ao_n.outputs["AO"], ao_rmp.inputs["Fac"])
        ao_mix = nt_f.nodes.new("ShaderNodeMix")
        ao_mix.data_type = 'RGBA'; ao_mix.blend_type = 'MULTIPLY'; ao_mix.inputs[0].default_value = 1.0
        nt_f.links.new(col_node.outputs[0], ao_mix.inputs[6])
        nt_f.links.new(ao_rmp.outputs["Color"], ao_mix.inputs[7])
        nt_f.links.new(ao_mix.outputs[2], bsdf.inputs["Base Color"])
        ns_r = nt_f.nodes.new("ShaderNodeTexNoise")
        ns_r.inputs["Scale"].default_value = 22.0; ns_r.inputs["Detail"].default_value = 4.0; ns_r.inputs["Roughness"].default_value = 0.55
        nt_f.links.new(tc_f.outputs["Object"], ns_r.inputs["Vector"])
        mr_r = nt_f.nodes.new("ShaderNodeMapRange"); mr_r.clamp = True
        mr_r.inputs["From Min"].default_value = 0.30; mr_r.inputs["From Max"].default_value = 0.70
        mr_r.inputs["To Min"].default_value = 0.22 if id_dark else 0.16
        mr_r.inputs["To Max"].default_value = 0.34 if id_dark else 0.28
        nt_f.links.new(ns_r.outputs["Fac"], mr_r.inputs["Value"])
        nt_f.links.new(mr_r.outputs["Result"], bsdf.inputs["Roughness"])
        bsdf.inputs["Metallic"].default_value = 0.22 if chrome_front else 0.0
        bsdf.inputs["Specular IOR Level"].default_value = 0.50 if chrome_front else 0.34
        bsdf.inputs["Coat Weight"].default_value = 0.35 if chrome_front else 0.42
        bsdf.inputs["Coat Roughness"].default_value = 0.08
        bsdf.inputs["Emission Color"].default_value = front_dim
        bsdf.inputs["Emission Strength"].default_value = 0.0

        mesh.materials.clear()
        mesh.materials.append(mat_front)
        mesh.materials.append(mat_side)

        obj = bpy.data.objects.new(f"C_{name}_{i}", mesh)
        if not cast_world_shadow:
            obj.visible_shadow = False
        link_obj(obj, col)
        obj.parent = root

        # Razor-clean Edge Split keeps curved 3D metallic chamfers & sidewalls silky smooth while locking crisp vector front edges!
        es = obj.modifiers.new("CrispEdgeSplit", 'EDGE_SPLIT')
        es.split_angle = math.radians(38.0)
        es.use_edge_angle = True

        # V12 ZERO CHEAP BLACK STICKER OUTLINE (CRim REMOVED -> pure sculptural 3D Blender porcelain + brushed metallic bevel & extrusion!)

        if curve_radius > 0.5:
            # Smooth tangent-continuous convex 3D editorial arch centered at (0, +R)
            ang = x_mid / curve_radius
            half_g = x_mid - x_left
            bx = math.sin(ang) * curve_radius - half_g * math.cos(ang)
            by = (1.0 - math.cos(ang)) * curve_radius - half_g * math.sin(ang)
            rot_z = ang
        else:
            bx, by, rot_z = x_left, 0.0, 0.0

        obj.location = (bx, by, bz_l)
        obj.rotation_euler = (math.pi * 0.5, 0.0, rot_z)
        char_entries.append({
            "obj": obj, "bsdf": bsdf, "col_node": col_node, "cs": cs, "ce": ce,
            "bx": bx, "by": by, "bz": bz_l, "rot_z": rot_z, "line_idx": li_l,
            "lit_col": front_lit, "dim_col": front_dim,
            "chrome": chrome_front, "emit_cap": lit_emit_cap,
            "word_idx": w_idx, "word_start": ws, "word_end": we,
            "char_in_word": c_idx, "word_len": w_len,
            "x_mid": x_mid, "x_norm": x_norm,
        })

    # WATERTIGHT DUAL-MATERIAL SCULPTED 3D INDONESIAN SUBTITLE (Principled BSDF + AO + Chamfer Bevel + Brushed Metallic Side!)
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
                "Fg", (0.98, 0.99, 1.0, 1.0), (0.36, 0.36, 0.44, 1.0),
                0.02, 0.22, 0.45, 0.08, (0.96, 0.98, 1.0, 1.0), 0.92
            )
            m_sd, sh_val = _make_sub_mat(
                "Side", (0.015, 0.032, 0.095, 1.0), (0.20, 0.20, 0.26, 1.0),
                0.88, 0.18, 0.72, 0.08, (0.015, 0.032, 0.095, 1.0), 0.0
            )
        m_sub.materials.clear()
        m_sub.materials.append(m_fg)
        m_sub.materials.append(m_sd)
        id_obj = bpy.data.objects.new(f"ID_{name}_Fg", m_sub)
        id_obj.rotation_euler = (math.pi * 0.5, 0.0, 0.0)
        sub_cx = 0.0
        if center_sub_to_bbox and char_entries:
            xs_ink = []
            for _ce_b in char_entries:
                _co = _ce_b["obj"]
                _cz = math.cos(_ce_b["rot_z"])
                for _v in _co.data.vertices:
                    xs_ink.append(_ce_b["bx"] + _v.co.x * _cz)
            if xs_ink:
                sub_cx = 0.5 * (min(xs_ink) + max(xs_ink))
        z_min_line = min((_ce_b.get("bz", 0.0) for _ce_b in char_entries), default=0.0)
        id_obj.location = (sub_cx, -0.014, z_min_line - size * 0.36 - id_size * 0.72)
        if not cast_world_shadow:
            id_obj.visible_shadow = False
        link_obj(id_obj, col); id_obj.parent = root
        es_sub = id_obj.modifiers.new("CrispEdgeSplit", 'EDGE_SPLIT')
        es_sub.split_angle = math.radians(38.0)
        es_sub.use_edge_angle = True

    return {
        "root": root, "chars": char_entries,
        "id_obj": id_obj, "id_val": id_val, "sh_obj": sh_obj, "sh_val": sh_val,
        "id_base_loc": tuple(id_obj.location) if id_obj else None,
        "sh_base_loc": tuple(sh_obj.location) if sh_obj else None,
        "t_start": words_data[0]["start"], "t_end": words_data[-1]["end"],
        "id_dark": id_dark,
        "total_w": total_w,
        "num_words": len(words_data),
        "words_meta": [(wd["text"], wd["start"], wd["end"]) for wd in words_data],
    }

def compute_word_sync_windows(entry, t_min, t_max, ent_dur, exit_dur,
                              word_sync=False, word_ent_dur=None, min_word_hold=0.25,
                              word_lead=0.10):
    """
    Compute deterministic per-word (t_in_start, t_in_dur, t_settled, hold_sec) windows.
    Guarantees every word in word_sync mode finishes arriving at least `min_word_hold` seconds
    before `t_exit_start = t_max - exit_dur` so word 2 NEVER collides with phrase exit!
    """
    words_meta = entry.get("words_meta") or [("", t_min, t_max)]
    t_exit_start = t_max - exit_dur
    windows = []
    if (not word_sync) or len(words_meta) <= 1:
        t_set = t_min + ent_dur
        hold = t_exit_start - t_set
        for _ in words_meta:
            windows.append((t_min, ent_dur, t_set, hold))
        return windows

    for w_idx, (_, ws, _we) in enumerate(words_meta):
        if w_idx == 0:
            w_start = t_min
            w_dur = ent_dur
        else:
            w_dur = word_ent_dur if word_ent_dur is not None else min(0.24, max(0.20, ent_dur * 0.60))
            ideal_start = ws - word_lead
            max_start = t_exit_start - min_word_hold - w_dur
            min_start = t_min + min(0.18, ent_dur * 0.52) * w_idx
            if max_start < min_start:
                w_start = max(t_min, max_start)
            else:
                w_start = max(min_start, min(ideal_start, max_start))
        t_set = w_start + w_dur
        hold = t_exit_start - t_set
        windows.append((w_start, w_dur, t_set, hold))
    return windows

def _apply_v16_char_shader(entry, ce, lit, pulse, vis_fade):
    dc, lc = ce["dim_col"], ce["lit_col"]
    ec = (lerp(dc[0], lc[0], lit), lerp(dc[1], lc[1], lit), lerp(dc[2], lc[2], lit), 1.0)
    emit_cap = min(1.55, float(ce.get("emit_cap", 1.32)))
    bsdf = ce["bsdf"]
    col_node = ce["col_node"]
    if ce["chrome"]:
        col_node.outputs[0].default_value = (0.98, 0.99, 1.0, 1.0) if lit > 0.15 else (0.76, 0.84, 0.96, 1.0)
        bsdf.inputs["Metallic"].default_value = 0.28
        bsdf.inputs["Specular IOR Level"].default_value = 0.62
        bsdf.inputs["Coat Weight"].default_value = 0.68
        bsdf.inputs["Coat Roughness"].default_value = 0.06
        bsdf.inputs["Emission Color"].default_value = (0.94, 0.97, 1.0, 1.0)
        bsdf.inputs["Emission Strength"].default_value = (lerp(0.38, 0.95, lit) * emit_cap + 0.24 * pulse) * vis_fade
    elif entry["id_dark"]:
        col_node.outputs[0].default_value = ec
        bsdf.inputs["Metallic"].default_value = 0.05
        bsdf.inputs["Specular IOR Level"].default_value = 0.45
        bsdf.inputs["Coat Weight"].default_value = 0.48
        bsdf.inputs["Coat Roughness"].default_value = 0.08
        bsdf.inputs["Emission Color"].default_value = ec
        bsdf.inputs["Emission Strength"].default_value = (lerp(0.0, 0.025, lit) + 0.02 * pulse) * vis_fade
    elif lc[0] > 0.60 and lc[1] < 0.28:
        col_node.outputs[0].default_value = ec
        bsdf.inputs["Metallic"].default_value = 0.06
        bsdf.inputs["Specular IOR Level"].default_value = 0.58
        bsdf.inputs["Coat Weight"].default_value = 0.78
        bsdf.inputs["Coat Roughness"].default_value = 0.06
        bsdf.inputs["Emission Color"].default_value = ec
        bsdf.inputs["Emission Strength"].default_value = (lerp(0.36, 1.02, lit) * emit_cap + 0.28 * pulse) * vis_fade
    else:
        col_node.outputs[0].default_value = ec
        bsdf.inputs["Metallic"].default_value = 0.03
        bsdf.inputs["Specular IOR Level"].default_value = 0.48
        bsdf.inputs["Coat Weight"].default_value = 0.56
        bsdf.inputs["Coat Roughness"].default_value = 0.06
        bsdf.inputs["Emission Color"].default_value = ec
        bsdf.inputs["Emission Strength"].default_value = (lerp(0.34, 0.92, lit) * emit_cap + 0.26 * pulse) * vis_fade
    # Keep porcelain/ink front 100% opaque (Alpha=1.0) during visible 3D moves -> ZERO Cycles dissolve grain or back-cap ghosts!
    bsdf.inputs["Alpha"].default_value = 1.0

def _animate_sculpted_phrase_v16(entry, t, style, t0, t1, ent_dur, exit_dur,
                                 exit_style=None, sub_style=None, word_sync=False,
                                 word_ent_dur=None, hold_drift=None, min_word_hold=0.25,
                                 word_lead=0.10, stagger_scale=1.0):
    """
    V16/V18 5-FAMILY EDITORIAL 3D KINETIC TYPOGRAPHY ENGINE (opt-in via v16_mode=True):
    - Editorial readable easing (ease_typo_in / ease_typo_out) so 3D motion is visibly sculpted, never instant!
    - True word-beat sync with guaranteed >= min_word_hold before t_exit_start (zero collision with exit).
    - Per-character staggered 3D exits (11 distinct directional/fold/split/recede/unfurl signatures).
    - Living subtle hold drift + varied 3D Indonesian subtitle choreography (6 distinct signatures).
    """
    n_ch = max(1, len(entry["chars"]))
    t_exit_start = t1 - exit_dur
    windows = compute_word_sync_windows(
        entry, t0, t1, ent_dur, exit_dur,
        word_sync=word_sync, word_ent_dur=word_ent_dur, min_word_hold=min_word_hold,
        word_lead=word_lead,
    )
    t_all_settled = max(w[2] for w in windows) if windows else (t0 + ent_dur)
    hold_span = max(0.10, t_exit_start - t_all_settled)
    u_hold = clamp01((t - t_all_settled) / hold_span)

    u_out_global = clamp01((t - t_exit_start) / max(0.06, exit_dur))
    global_fade = 1.0 - smootherstep(clamp01((u_out_global - 0.35) / 0.65))
    # Fast subtitle exit completes in the first 62% of exit -> ZERO orphan or dual-stacked subtitles!
    sub_fade_out = 1.0 - smootherstep(clamp01(u_out_global / 0.62))

    ex_cap = 0.008 if exit_style == 'depth_recede' else 0.012
    ex_stagger = min(ex_cap, (exit_dur * 0.24) / max(1, n_ch - 1)) if n_ch > 1 else 0.0
    ex_char_dur = max(0.09, exit_dur - ex_stagger * (n_ch - 1))

    st_s = max(0.40, min(1.25, float(stagger_scale)))
    for idx_c, ce in enumerate(entry["chars"]):
        w_idx = int(ce.get("word_idx", 0))
        w_start, w_dur, _w_set, _w_hold = windows[min(w_idx, len(windows) - 1)]
        if word_sync and entry.get("num_words", 1) > 1:
            local_i = int(ce.get("char_in_word", 0))
            local_n = max(1, int(ce.get("word_len", 1)))
            st_cap = (0.032 if w_idx == 0 else 0.018) * st_s
            st_frac = (0.38 if w_idx == 0 else 0.26) * st_s
            stagger_c = min(st_cap, (w_dur * st_frac) / max(1, local_n - 1)) if local_n > 1 else 0.0
            char_in_dur = max(0.10, w_dur - stagger_c * (local_n - 1))
            t_ch_in = w_start + local_i * stagger_c
        else:
            if style == 'arch_fan':
                stagger_c = min(0.028 * st_s, (ent_dur * 0.28 * st_s) / max(1, n_ch - 1)) if n_ch > 1 else 0.0
                char_in_dur = max(0.14, ent_dur - stagger_c * (n_ch - 1))
                # Center-outward stagger for convex 3D arch fan!
                dist_rank = abs(idx_c - (n_ch - 1) * 0.5) / max(0.5, (n_ch - 1) * 0.5)
                t_ch_in = t0 + dist_rank * stagger_c * max(1, n_ch - 1)
            else:
                stagger_c = min(0.036 * st_s, (ent_dur * 0.38 * st_s) / max(1, n_ch - 1)) if n_ch > 1 else 0.0
                char_in_dur = max(0.13, ent_dur - stagger_c * (n_ch - 1))
                t_ch_in = t0 + idx_c * stagger_c

        u_in = clamp01((t - t_ch_in) / char_in_dur)

        # Per-character staggered exit order matched to exit direction
        if exit_style in ('reverse_flip', 'ethereal_rise', 'wind_right'):
            ex_rank = (n_ch - 1 - idx_c)
        elif exit_style in ('curtain_split', 'arch_dissolve'):
            ex_rank = abs(idx_c - (n_ch - 1) * 0.5) * 1.6
        else:
            ex_rank = idx_c
        t_ch_out = t_exit_start + min(ex_rank, n_ch - 1) * ex_stagger
        u_out_c = clamp01((t - t_ch_out) / ex_char_dur)

        # Hide completely before character launches or after exit finishes (prevents dark sidewall ghosts!)
        if u_in <= 1e-4 or u_out_c >= 0.992:
            ce["obj"].hide_render = True
            ce["obj"].hide_viewport = True
            ce["obj"].scale = (0.001, 0.001, 0.001)
            continue

        ce["obj"].hide_render = False
        ce["obj"].hide_viewport = False

        e_in = ease_typo_in(u_in)
        rem = 1.0 - e_in
        ov = 0.042 * math.sin(math.pi * clamp01((u_in - 0.45) / 0.55)) if u_in > 0.45 else 0.0

        e_out = ease_typo_out(u_out_c)
        # Clean physical scale envelope: rapid crisp reveal (0..0.14) and crisp end-fold (0.74..1.0)
        in_env = smootherstep(clamp01(u_in / 0.14))
        out_env = 1.0 - smootherstep(clamp01((u_out_c - 0.74) / 0.26))
        vis_fade = clamp01(u_in / 0.12) * (1.0 - smootherstep(clamp01((u_out_c - 0.66) / 0.34)))

        cs, cend = ce["cs"], ce["ce"]
        u_lit = clamp01((t - (cs - 0.03)) / max(0.05, cend - cs))
        pulse = math.sin(math.pi * u_lit) if (0.0 < u_lit < 1.0) else 0.0
        lit = smootherstep(u_lit)
        pop_scale = 1.0 + 0.055 * pulse
        pop_fwd = -0.055 * pulse

        xn = float(ce.get("x_norm", 0.0))
        sign_c = -1.0 if (idx_c % 2 == 0) else 1.0
        dx, dy, dz = 0.0, pop_fwd, 0.020 * pulse
        rx, ry, rz = math.pi * 0.5, 0.0, ce["rot_z"]
        sc_in = 1.0

        # ---- 1. ENTRANCE CHOREOGRAPHY (5 FAMILIES) ----
        if style == 'mech_flip':
            # Family A: 3D vertical louver/flip-clock unfold + tight tracking lock
            rz += math.radians(78.0 * rem)
            rx += math.radians(-12.0 * rem)
            dx += 0.22 * xn * rem
            dy += 0.28 * rem
            dz += -0.22 * rem
            sc_in = lerp(0.55, 1.0, e_in) + ov

        elif style == 'mech_track':
            # Family A (Dava Ulus): Horizontal tracking collapse + alternating Z-plane convergence
            dx += 0.72 * xn * rem
            dy += 0.42 * sign_c * rem
            dz += 0.12 * sign_c * rem
            rz += math.radians(-26.0 * sign_c * rem)
            sc_in = lerp(0.76, 1.0, e_in) + ov * 0.8

        elif style == 'lateral_whip':
            # Family B: Directional left-to-right whip-slide with controlled yaw bank
            dx += -1.15 * rem
            dy += 0.20 * rem
            rz += math.radians(-14.0 * rem)
            sc_in = lerp(0.80, 1.0, e_in) + ov

        elif style == 'lateral_whip_r':
            # Family B (opposing axis): Cohesive right-to-left whip-slide
            dx += 0.95 * rem
            dy += 0.20 * rem
            rz += math.radians(14.0 * rem)
            sc_in = lerp(0.80, 1.0, e_in) + ov

        elif style == 'beat_snap':
            # Family B (my mine gueh / WEST SIIIIIIIDE): Punchy beat-pop snap with crisp overshoot
            dz += 0.44 * rem - 0.04 * ov
            dy += 0.30 * rem
            rx += math.radians(-14.0 * rem)
            sc_in = lerp(0.74, 1.0, e_in) + ov * 1.25

        elif style == 'arch_fan':
            # Family C (Just The Way You Are 3D): Convex arch center-outward petal fan-out (zero edge-on collapse!)
            dx += -0.38 * xn * rem
            dy += 0.42 * rem
            dz += -0.22 * rem
            rz += math.radians(-18.0 * xn * rem)
            rx += math.radians(-12.0 * rem)
            sc_in = lerp(0.58, 1.0, e_in) + ov

        elif style == 'orbital_arc':
            # Family C (Dolphin in Town): Curved perspective arc sweep into reading plane
            ang_in = math.radians(48.0 * rem)
            dx += -0.82 * math.sin(ang_in)
            dy += 0.92 * (1.0 - math.cos(ang_in))
            dz += -0.28 * rem
            rz += ang_in * 0.65
            sc_in = lerp(0.54, 1.0, e_in) + ov

        elif style == 'gravity_drop':
            # Family D: Weighted overhead gravity drop with damped settle
            dz += 1.05 * rem - 0.05 * ov
            dy += 0.24 * rem
            rx += math.radians(-22.0 * rem)
            sc_in = lerp(1.24, 1.0, e_in) - ov * 0.30

        elif style == 'corridor_push':
            # Family D: Deep corridor parallax rush into focus plane
            dy += 2.55 * rem
            dz += -0.18 * rem
            rx += math.radians(14.0 * rem)
            sc_in = lerp(0.42, 1.0, e_in) + ov * 0.8

        elif style == 'horizon_rise':
            # Family E: Architectural dawn emergence rising over rooftop horizon
            dz += -0.92 * rem
            dy += 0.24 * rem
            rx += math.radians(-24.0 * rem)
            sc_in = lerp(0.62, 1.0, e_in) + ov * 0.7

        else:  # 'petal_bloom'
            # Family E: Delicate poetic radial bloom for dawn finale
            ang_p = math.radians(38.0 * rem)
            dx += 0.42 * xn * rem
            dy += 0.55 * rem
            dz += -0.34 * rem + 0.16 * sign_c * math.sin(ang_p)
            rz += math.radians(18.0 * sign_c * rem)
            rx += math.radians(-14.0 * rem)
            sc_in = lerp(0.48, 1.0, e_in) + ov * 0.8

        # ---- 2. SUBTLE LIVING HOLD DRIFT (keeps 3D typography alive, never frozen, <=0.05m) ----
        h_amt = (u_hold - 0.5) * (1.0 - e_out)
        if hold_drift == 'float_up':
            dz += 0.055 * h_amt
        elif hold_drift == 'track_breathe':
            dx += 0.045 * xn * u_hold * (1.0 - e_out)
        elif hold_drift == 'drift_left':
            dx += -0.060 * h_amt
        elif hold_drift == 'drift_right':
            dx += 0.060 * h_amt
        elif hold_drift == 'arch_open':
            dx += 0.040 * xn * u_hold * (1.0 - e_out)
            dz += 0.030 * h_amt
        elif hold_drift == 'still_poise':
            dz += 0.022 * h_amt

        # ---- 3. DISTINCT STAGGERED 3D EXIT CHOREOGRAPHY (visible BEFORE scale-fold!) ----
        sc_out = 1.0
        if e_out > 0.0:
            ex = exit_style or 'top_flip'
            if ex == 'top_flip':
                rx += math.radians(78.0 * e_out)
                dz += 0.36 * e_out
                dy += -0.40 * e_out
            elif ex == 'sweep_left':
                dx += -1.35 * e_out
                rz += math.radians(-16.0 * e_out)
                dy += -0.32 * e_out
            elif ex == 'curtain_split':
                side_s = -1.0 if xn < 0.0 else 1.0
                dx += side_s * (0.45 + 0.65 * abs(xn)) * e_out
                rz += math.radians(side_s * 22.0 * e_out)
                dy += -0.48 * e_out
            elif ex == 'drop_away':
                dz += -0.92 * e_out
                rx += math.radians(26.0 * e_out)
                dy += -0.28 * e_out
            elif ex == 'depth_recede':
                dy += 2.15 * e_out
                dz += 0.18 * e_out
                sc_out = lerp(1.0, 0.52, e_out)
            elif ex == 'reverse_flip':
                rz += math.radians(-82.0 * e_out)
                dy += -0.38 * e_out
                dz += 0.14 * e_out
            elif ex == 'sky_unfurl':
                dz += 1.05 * e_out
                dx += 0.35 * xn * e_out
                rx += math.radians(-24.0 * e_out)
                dy += -0.48 * e_out
            elif ex == 'wind_right':
                dx += 1.48 * e_out
                dz += 0.28 * e_out
                rz += math.radians(18.0 * e_out)
            elif ex == 'arch_dissolve':
                dx += 0.58 * xn * e_out
                dz += 0.44 * e_out
                dy += 0.60 * e_out
                sc_out = lerp(1.0, 0.78, e_out)
            elif ex == 'sweep_right_up':
                dx += 1.22 * e_out
                dz += 0.52 * e_out
                rz += math.radians(14.0 * e_out)
            else:  # 'ethereal_rise'
                dz += 0.78 * e_out
                dy += 0.35 * e_out
                sc_out = lerp(1.0, 1.08, e_out)

        sc = max(0.002, sc_in * pop_scale * sc_out * in_env * out_env)
        ce["obj"].location = (ce["bx"] + dx, ce["by"] + dy, ce.get("bz", 0.0) + dz)
        ce["obj"].rotation_euler = (rx, ry, rz)
        ce["obj"].scale = (sc, sc, sc)
        _apply_v16_char_shader(entry, ce, lit, pulse, vis_fade)

    # ---- 4. VARIED 3D INDONESIAN SUBTITLE CHOREOGRAPHY ----
    sst = sub_style or 'rise_soft'
    sub_t0 = (windows[1][0] - 0.04) if (sst == 'word2_sync' and len(windows) > 1) else (t0 + 0.08)
    sub_in_dur = 0.20 if sst == 'word2_sync' else 0.24
    u_sub_in = clamp01((t - sub_t0) / sub_in_dur)
    e_sub_in = ease_typo_in(u_sub_in)
    e_sub_out = ease_typo_out(clamp01(u_out_global / 0.72))
    sub_rem = 1.0 - e_sub_in
    sub_alpha = smootherstep(clamp01(u_sub_in / 0.30)) * sub_fade_out

    sub_dx, sub_dy, sub_dz, sub_sc = 0.0, 0.0, 0.0, 1.0
    if sst == 'slide_left':
        sub_dx = 0.42 * sub_rem - 0.34 * e_sub_out
    elif sst == 'slide_right':
        sub_dx = -0.42 * sub_rem + 0.34 * e_sub_out
    elif sst == 'scale_center':
        sub_sc = max(0.02, lerp(0.72, 1.0, e_sub_in) * lerp(1.0, 0.80, e_sub_out))
        sub_dz = -0.06 * sub_rem + 0.08 * e_sub_out
    elif sst == 'drop_soft':
        sub_dz = 0.16 * sub_rem - 0.20 * e_sub_out
    elif sst == 'word2_sync':
        sub_dz = -0.18 * sub_rem + 0.16 * e_sub_out
        sub_sc = max(0.02, lerp(0.88, 1.0, e_sub_in) * lerp(1.0, 0.90, e_sub_out))
    else:  # 'rise_soft'
        sub_dz = -0.22 * sub_rem + 0.16 * e_sub_out

    for key_o, key_loc in (("id_obj", "id_base_loc"), ("sh_obj", "sh_base_loc")):
        so = entry.get(key_o)
        if so:
            bl = entry.get(key_loc)
            if bl is None:
                bl = (so.get("base_x", so.location.x), so.get("base_y", so.location.y), so.get("base_z", so.location.z))
                entry[key_loc] = bl
            so.location = (bl[0] + sub_dx, bl[1] + sub_dy, bl[2] + sub_dz)
            so.scale = (sub_sc, sub_sc, sub_sc)
            so.hide_render = (sub_alpha < 0.005)
            so.hide_viewport = (sub_alpha < 0.005)
    if entry["id_val"]:
        entry["id_val"].outputs[0].default_value = 0.98 * sub_alpha
    if entry["sh_val"]:
        entry["sh_val"].outputs[0].default_value = 0.98 * sub_alpha
    return float(global_fade)

def _apply_editorial_calm_char_shader(entry, ce, lit, w_pulse, c_pulse, vis_fade, energy_tier=0.0):
    """
    V20/V25 Living Karaoke Shader for Editorial Calm 3D Typography:
    - Keeps Alpha=1.0 strictly (0% Cycles dissolve grain!).
    - Clear 3-stage karaoke contrast with opt-in energy_tier escalation (0.0 poetic -> 1.0 cathedral climax!).
    - Dawn rooftop (id_dark=True): shifts smoothly from muted pastel-slate dim_col -> bold deep ink lit_col + specular sheen!
    """
    dc, lc = ce["dim_col"], ce["lit_col"]
    et = clamp01(float(energy_tier))
    hi_u = clamp01(lit * 0.85 + w_pulse * (0.45 + 0.12 * et) + c_pulse * 0.25)
    ec = (lerp(dc[0], lc[0], hi_u), lerp(dc[1], lc[1], hi_u), lerp(dc[2], lc[2], hi_u), 1.0)
    emit_cap = min(1.65, float(ce.get("emit_cap", 1.38)))
    bsdf = ce["bsdf"]
    col_node = ce["col_node"]
    wp_em = lerp(0.38, 0.58, et)
    if ce["chrome"]:
        col_node.outputs[0].default_value = (lerp(0.68, 0.99, hi_u), lerp(0.78, 0.99, hi_u), lerp(0.94, 1.00, hi_u), 1.0)
        bsdf.inputs["Metallic"].default_value = 0.26
        bsdf.inputs["Specular IOR Level"].default_value = 0.62
        bsdf.inputs["Coat Weight"].default_value = lerp(0.45, 0.82, hi_u)
        bsdf.inputs["Coat Roughness"].default_value = 0.06
        bsdf.inputs["Emission Color"].default_value = (0.95, 0.98, 1.0, 1.0)
        bsdf.inputs["Emission Strength"].default_value = (lerp(0.24, 0.98, lit) * emit_cap + wp_em * w_pulse + 0.16 * c_pulse) * vis_fade
    elif entry["id_dark"]:
        # Dawn sky: vivid albedo deepening (soft dusty mauve/slate -> velvet wine-crimson / ink-navy!) + sunlit coat glint
        col_node.outputs[0].default_value = ec
        bsdf.inputs["Metallic"].default_value = lerp(0.02, 0.08, hi_u)
        bsdf.inputs["Specular IOR Level"].default_value = lerp(0.32, 0.62, hi_u)
        bsdf.inputs["Coat Weight"].default_value = lerp(0.26, 0.86, max(lit, w_pulse))
        bsdf.inputs["Coat Roughness"].default_value = lerp(0.16, 0.05, max(lit, w_pulse))
        bsdf.inputs["Emission Color"].default_value = ec
        bsdf.inputs["Emission Strength"].default_value = (lerp(0.04, 0.0, lit) + 0.012 * w_pulse) * vis_fade
    elif lc[0] > 0.60 and lc[1] < 0.28:
        # Coral-Crimson Climax ("kimi ga kirai da"): calm rose-burgundy unsung -> blazing neon coral-pink active!
        col_node.outputs[0].default_value = ec
        bsdf.inputs["Metallic"].default_value = 0.06
        bsdf.inputs["Specular IOR Level"].default_value = 0.58
        bsdf.inputs["Coat Weight"].default_value = lerp(0.48, 0.88, hi_u)
        bsdf.inputs["Coat Roughness"].default_value = 0.06
        bsdf.inputs["Emission Color"].default_value = ec
        bsdf.inputs["Emission Strength"].default_value = (lerp(0.24, 1.05, lit) * emit_cap + (wp_em + 0.04) * w_pulse + 0.18 * c_pulse) * vis_fade
    else:
        # Luminous Night Porcelain: soft cool twilight silver unsung -> radiant pearl-white active karaoke sweep!
        col_node.outputs[0].default_value = ec
        bsdf.inputs["Metallic"].default_value = 0.03
        bsdf.inputs["Specular IOR Level"].default_value = 0.48
        bsdf.inputs["Coat Weight"].default_value = lerp(0.38, 0.78, hi_u)
        bsdf.inputs["Coat Roughness"].default_value = 0.06
        bsdf.inputs["Emission Color"].default_value = ec
        bsdf.inputs["Emission Strength"].default_value = (lerp(0.22, 0.96, lit) * emit_cap + wp_em * w_pulse + 0.16 * c_pulse) * vis_fade
    bsdf.inputs["Alpha"].default_value = 1.0

def _animate_sculpted_phrase_editorial_calm(entry, t, style, t0, t1, ent_dur, exit_dur,
                                            exit_style=None, hold_drift=None, energy_tier=0.0):
    """
    V20/V25 EDITORIAL CALM 3D KINETIC TYPOGRAPHY ENGINE (opt-in via editorial_calm=True):
    - Gentle non-pop-in entrance scaling smoothly via energy_tier (0.0 poetic calm -> 1.0 130-BPM cathedral climax).
    - Full clause visible from start paired with vivid 3-stage karaoke word/syllable highlight & Z-punch.
    - Exact zero-ghost unison exit lockstep: whenever Romaji max scale <= 0.05, subtitle & shadow are 100% hidden!
    """
    et = clamp01(float(energy_tier))
    n_ch = max(1, len(entry["chars"]))
    t_exit_start = t1 - exit_dur
    # V25 UNISON LOCKSTEP EXIT: Romaji & 3D Indonesian subtitle share identical ex_char_dur + hard <=0.05 cutoff!
    rom_exit_dur = max(0.14, exit_dur)
    t_all_settled = t0 + ent_dur
    hold_span = max(0.12, t_exit_start - t_all_settled)
    u_hold = clamp01((t - t_all_settled) / hold_span)

    u_out_global = clamp01((t - t_exit_start) / max(0.08, exit_dur))
    global_fade = 1.0 - smootherstep(clamp01((u_out_global - 0.14) / 0.76))

    if style == 'calm_unison':
        stagger_c = min(0.0020, (ent_dur * 0.06) / max(1, n_ch - 1)) if n_ch > 1 else 0.0
    else:
        stagger_c = min(0.016, (ent_dur * lerp(0.24, 0.18, et)) / max(1, n_ch - 1)) if n_ch > 1 else 0.0
    char_in_dur = max(0.16, ent_dur - stagger_c * (n_ch - 1))

    ex_stagger = min(0.0012, (rom_exit_dur * 0.05) / max(1, n_ch - 1)) if n_ch > 1 else 0.0
    ex_char_dur = max(0.12, rom_exit_dur - ex_stagger * (n_ch - 1))

    in_feath = lerp(0.36, 0.22, et)
    tr_s = lerp(1.00, 1.36, et)
    rom_max_sc = 0.0

    for idx_c, ce in enumerate(entry["chars"]):
        if style == 'calm_bloom':
            dist_rank = abs(idx_c - (n_ch - 1) * 0.5) / max(0.5, (n_ch - 1) * 0.5)
            t_ch_in = t0 + dist_rank * stagger_c * max(1, n_ch - 1)
        else:
            t_ch_in = t0 + idx_c * stagger_c
        u_in = clamp01((t - t_ch_in) / char_in_dur)

        if exit_style in ('calm_drift_up', 'calm_recede'):
            ex_rank = idx_c
        elif exit_style == 'calm_bloom_out':
            ex_rank = abs(idx_c - (n_ch - 1) * 0.5) * 1.4
        else:
            ex_rank = (n_ch - 1 - idx_c)
        t_ch_out = t_exit_start + min(ex_rank, n_ch - 1) * ex_stagger
        u_out_c = clamp01((t - t_ch_out) / ex_char_dur)
        u_out_fade_c = clamp01((u_out_c - 0.14) / 0.76)
        out_env = 1.0 - smootherstep(u_out_fade_c)

        if u_in <= 1e-4 or out_env < 0.052:
            ce["obj"].hide_render = True
            ce["obj"].hide_viewport = True
            ce["obj"].scale = (0.001, 0.001, 0.001)
            continue

        ce["obj"].hide_render = False
        ce["obj"].hide_viewport = False

        e_calm = ease_editorial_in(u_in)
        e_in = lerp(e_calm, cubic_bezier_ease(0.16, 0.86, 0.24, 1.00, u_in), et * 0.72) if et > 0.001 else e_calm
        rem = 1.0 - e_in
        e_out = ease_editorial_out(u_out_c)

        # Smooth scale feather (poetic 36% -> crisp 22% on climax) -> zero pop-in, zero fragmented line exit!
        in_env = smootherstep(clamp01(u_in / in_feath))
        vis_fade = clamp01(u_in / lerp(0.28, 0.20, et)) * out_env

        # Living 3-stage karaoke highlight & beat Z-punch driven by exact word & syllable timestamps!
        cs, cend = ce["cs"], ce["ce"]
        ws, we = ce.get("word_start", cs), ce.get("word_end", cend)
        u_lit = clamp01((t - (cs - 0.02)) / max(0.06, cend - cs))
        lit = smootherstep(u_lit)
        c_pulse = math.sin(math.pi * u_lit) if (0.0 < u_lit < 1.0) else 0.0
        w_prog = clamp01((t - ws) / max(0.10, we - ws))
        w_pulse = math.sin(math.pi * w_prog) if (0.0 < w_prog < 1.0) else 0.0

        pop_scale = lerp(0.972, 1.016 + 0.014 * et, lit) + lerp(0.040, 0.095, et) * w_pulse + lerp(0.016, 0.026, et) * c_pulse
        pop_fwd = 0.024 * (1.0 - lit) - lerp(0.052, 0.135, et) * w_pulse - 0.020 * c_pulse
        pop_z = lerp(0.024, 0.044, et) * w_pulse + 0.012 * c_pulse

        xn = float(ce.get("x_norm", 0.0))
        dx, dy, dz = 0.0, pop_fwd, pop_z
        rx, ry, rz = math.pi * 0.5, 0.0, ce["rot_z"]
        sc_in = lerp(lerp(0.86, 0.78, et), 1.0, e_in)

        # Restrained, filmic 3D entrance glides scaled cleanly by energy_tier (zero chaotic leaps!)
        if style == 'calm_drift_l':
            dx += -0.44 * tr_s * rem
            dy += 0.14 * tr_s * rem
            rz += math.radians(-5.0 * tr_s * rem)
        elif style == 'calm_drift_r':
            dx += 0.44 * tr_s * rem
            dy += 0.14 * tr_s * rem
            rz += math.radians(5.0 * tr_s * rem)
        elif style == 'calm_depth':
            dy += 0.68 * tr_s * rem
            dz += -0.10 * tr_s * rem
            rx += math.radians(6.0 * tr_s * rem)
            sc_in = lerp(lerp(0.78, 0.70, et), 1.0, e_in)
        elif style == 'calm_bloom':
            dx += -0.18 * tr_s * xn * rem
            dy += 0.22 * tr_s * rem
            dz += -0.16 * tr_s * rem
            rz += math.radians(-6.5 * tr_s * xn * rem)
            sc_in = lerp(lerp(0.82, 0.74, et), 1.0, e_in)
        elif style == 'calm_unison':
            dz += -0.22 * tr_s * rem
            dy += 0.14 * tr_s * rem
            rx += math.radians(-5.0 * tr_s * rem)
            sc_in = lerp(lerp(0.88, 0.80, et), 1.0, e_in)
        else:  # 'calm_rise'
            dz += -0.34 * tr_s * rem
            dy += 0.16 * tr_s * rem
            rx += math.radians(-8.0 * tr_s * rem)

        # Whisper-soft living hold drift (keeps 3D typography breathing organically)
        h_amt = (u_hold - 0.5) * (1.0 - e_out)
        if hold_drift == 'drift_left':
            dx += -0.045 * h_amt
        elif hold_drift == 'drift_right':
            dx += 0.045 * h_amt
        elif hold_drift == 'still_poise':
            dz += 0.018 * h_amt
        else:  # 'float_up'
            dz += 0.036 * h_amt

        # Gentle velvet 3D departure
        sc_out = 1.0
        if e_out > 0.0:
            ex = exit_style or 'calm_drift_up'
            if ex == 'calm_recede':
                dy += 0.72 * e_out
                dz += 0.10 * e_out
                sc_out = lerp(1.0, 0.86, e_out)
            elif ex == 'calm_bloom_out':
                dx += 0.22 * xn * e_out
                dz += 0.24 * e_out
                dy += 0.28 * e_out
                sc_out = lerp(1.0, 0.90, e_out)
            else:  # 'calm_drift_up'
                dz += 0.36 * e_out
                dy += 0.18 * e_out
                sc_out = lerp(1.0, 0.92, e_out)

        sc = max(0.002, sc_in * pop_scale * sc_out * in_env * out_env)
        if sc > rom_max_sc:
            rom_max_sc = sc
        ce["obj"].location = (ce["bx"] + dx, ce["by"] + dy, ce.get("bz", 0.0) + dz)
        ce["obj"].rotation_euler = (rx, ry, rz)
        ce["obj"].scale = (sc, sc, sc)
        _apply_editorial_calm_char_shader(entry, ce, lit, w_pulse, c_pulse, vis_fade, energy_tier=et)

    # OPSI 3A + V25 ZERO-GHOST LOCKSTEP: 3D Indonesian subtitle shares exact ex_char_dur & hides strictly whenever Romaji scale <= 0.05!
    sub_t0 = t0 + 0.03
    sub_in_dur = min(0.30, ent_dur * 0.88)
    u_sub_in = clamp01((t - sub_t0) / max(0.10, sub_in_dur))
    e_sub_in = ease_editorial_in(u_sub_in)
    u_sub_raw = clamp01((t - t_exit_start) / ex_char_dur)
    u_sub_out = clamp01((u_sub_raw - 0.14) / 0.76)
    e_sub_out = ease_editorial_out(u_sub_raw)
    sub_out_env = 1.0 - smootherstep(u_sub_out)
    sub_alpha = smootherstep(clamp01(u_sub_in / 0.44)) * sub_out_env
    # Guarantee 0-frame subtitle/shadow ghost once Romaji has shrunk to <= 0.05 during exit!
    in_exit_phase = (t >= t_exit_start)
    sub_vis_ok = (sub_alpha >= 0.035) and ((not in_exit_phase) or (rom_max_sc > 0.05))
    sub_dz = -0.10 * (1.0 - e_sub_in) + 0.14 * e_sub_out
    sub_sc = max(0.02, lerp(0.94, 1.0, e_sub_in) * lerp(1.0, 0.76, e_sub_out) * (0.28 + 0.72 * sub_out_env))

    for key_o, key_loc in (("id_obj", "id_base_loc"), ("sh_obj", "sh_base_loc")):
        so = entry.get(key_o)
        if so:
            bl = entry.get(key_loc)
            if bl is None:
                bl = (so.get("base_x", so.location.x), so.get("base_y", so.location.y), so.get("base_z", so.location.z))
                entry[key_loc] = bl
            so.location = (bl[0], bl[1], bl[2] + sub_dz)
            so.scale = (sub_sc, sub_sc, sub_sc)
            so.hide_render = (not sub_vis_ok)
            so.hide_viewport = (not sub_vis_ok)
    eff_sub_a = 0.98 * sub_alpha if sub_vis_ok else 0.0
    if entry["id_val"]:
        entry["id_val"].outputs[0].default_value = eff_sub_a
    if entry["sh_val"]:
        entry["sh_val"].outputs[0].default_value = eff_sub_a
    return float(global_fade)

def animate_sculpted_phrase(entry, t, style='hinge_flip', t_min=None, t_max=None, ent_dur=0.40, exit_dur=0.18,
                            v16_mode=False, editorial_calm=False, exit_style=None, sub_style=None,
                            word_sync=False, word_ent_dur=None, hold_drift=None, min_word_hold=0.25,
                            word_lead=0.10, stagger_scale=1.0, energy_tier=0.0):
    """
    V9 / V16 / V20 / V25 VISIBLY ANIMATED 3D KINETIC TYPOGRAPHY ENGINE:
    - Default (v16_mode=False, editorial_calm=False): 100% backwards-compatible V9 path for Act III-IV.
    - Opt-in (v16_mode=True): V16/V18 5-family engine for Act II.
    - Opt-in (editorial_calm=True): V20/V25 calm readable whole-clause engine with 3-tier energy_tier & zero-ghost subtitle lockstep.
    """
    t0 = entry["t_start"] if t_min is None else t_min
    t1 = entry["t_end"]   if t_max is None else t_max
    vis = (t0 <= t < t1)
    set_tree_vis(entry["root"], vis)
    if not vis:
        return 0.0
    if editorial_calm:
        return _animate_sculpted_phrase_editorial_calm(
            entry, t, style, t0, t1, ent_dur, exit_dur,
            exit_style=exit_style, hold_drift=hold_drift, energy_tier=energy_tier,
        )
    if v16_mode:
        return _animate_sculpted_phrase_v16(
            entry, t, style, t0, t1, ent_dur, exit_dur,
            exit_style=exit_style, sub_style=sub_style,
            word_sync=word_sync, word_ent_dur=word_ent_dur,
            hold_drift=hold_drift, min_word_hold=min_word_hold,
            word_lead=word_lead, stagger_scale=stagger_scale,
        )

    n_ch = max(1, len(entry["chars"]))
    u_out = clamp01((t - (t1 - exit_dur)) / max(0.06, exit_dur))
    e_out = u_out * u_out * u_out  # snappy cubic ease-in exit
    global_fade = 1.0 - smootherstep(u_out)

    # Snappy Alight-Motion stagger so ALL letters settle rapidly into razor-sharp reading hold!
    stagger = min(0.024, (ent_dur * 0.36) / max(1, n_ch - 1)) if n_ch > 1 else 0.0
    char_in_dur = max(0.14, ent_dur - stagger * (n_ch - 1))

    for idx_c, ce in enumerate(entry["chars"]):
        cs, cend = ce["cs"], ce["ce"]
        u_in = clamp01((t - (t0 + idx_c * stagger)) / char_in_dur)
        # Asymmetric whip-in curve (FluidMotionEngine): fast launch -> silky zero-jerk reading settle!
        e_in = ease_whip_in(u_in)
        rem = 1.0 - e_in
        ov = 0.035 * math.sin(math.pi * clamp01((u_in - 0.50) / 0.50)) if u_in > 0.50 else 0.0

        u_lit = clamp01((t - (cs - 0.03)) / max(0.05, cend - cs))
        pulse = math.sin(math.pi * u_lit) if (0.0 < u_lit < 1.0) else 0.0
        lit = smootherstep(u_lit)
        # Spotify-style per-syllable micro physical pop toward viewer when actively sung!
        pop_scale = 1.0 + 0.055 * pulse
        pop_fwd = -0.055 * pulse

        dx, dy, dz = 0.0, 0.0, 0.0
        rx, ry, rz = math.pi * 0.5, 0.0, ce["rot_z"]
        sc = 1.0

        if style == 'hinge_flip':
            rz += math.radians(74.0 * rem)
            rx += math.radians(-14.0 * rem)
            dz  = -0.26 * rem + 0.020 * pulse
            dy  =  0.30 * rem + pop_fwd - 1.90 * e_out
            sc  = max(0.02, lerp(0.45, 1.0, e_in) + ov) * pop_scale * lerp(1.0, 1.22, e_out)

        elif style == 'whip_slide':
            # Dava Ulus / Alight Motion snappy lateral whip-in with subtle yaw settle -> opposite smooth slide exit!
            dx  = -1.45 * rem + 1.20 * e_out
            dy  =  0.22 * rem + pop_fwd - 0.85 * e_out
            dz  =  0.022 * pulse
            rz += math.radians(-18.0 * rem + 12.0 * e_out)
            sc  = max(0.02, lerp(0.72, 1.0, e_in) + ov) * pop_scale * lerp(1.0, 0.92, e_out)

        elif style == 'spiral_bloom':
            # Staggered radial arc bloom with expressive editorial twist!
            ang_sp = math.radians(52.0 * rem)
            sign_c = -1.0 if (idx_c % 2 == 0) else 1.0
            dx  =  0.55 * math.sin(ang_sp) * sign_c
            dy  =  0.85 * rem + pop_fwd - 1.65 * e_out
            dz  = -0.42 * rem + 0.024 * pulse + 0.35 * e_out
            rx += math.radians(-22.0 * rem)
            rz += math.radians(24.0 * rem * sign_c)
            sc  = max(0.02, lerp(0.32, 1.0, e_in) + ov) * pop_scale * lerp(1.0, 1.18, e_out)

        elif style == 'wave_cascade' or style == 'zipper_split':
            dz  = -0.50 * rem + 0.022 * pulse
            dy  =  0.55 * rem + pop_fwd - 2.00 * e_out
            rx += math.radians(20.0 * rem)
            sc  = max(0.02, lerp(0.46, 1.0, e_in) + ov) * pop_scale * lerp(1.0, 1.22, e_out)

        elif style == 'slam_drop':
            dz  = 0.98 * rem - 0.05 * ov + 0.022 * pulse
            dy  = 0.28 * rem + pop_fwd - 2.15 * e_out
            rx += math.radians(-18.0 * rem)
            sc  = max(0.02, lerp(1.38, 1.0, e_in) - ov * 0.35) * pop_scale * lerp(1.0, 1.24, e_out)

        elif style == 'depth_rush':
            dy  = 2.85 * rem + pop_fwd - 2.40 * e_out
            dz  = -0.22 * rem + 0.020 * pulse
            rx += math.radians(18.0 * rem)
            sc  = max(0.02, lerp(0.34, 1.0, e_in) + ov) * pop_scale * lerp(1.0, 1.28, e_out)

        elif style == 'ribbon_arc':
            ang_in = math.radians(44.0 * rem)
            dx  = -0.68 * math.sin(ang_in)
            dy  =  0.95 * (1.0 - math.cos(ang_in)) + pop_fwd - 1.85 * e_out
            dz  = -0.30 * rem + 0.022 * pulse
            rz += ang_in * 0.60
            sc  = max(0.02, lerp(0.42, 1.0, e_in) + ov) * pop_scale * lerp(1.0, 1.18, e_out)

        else:  # 'monolith_rise'
            dz  = -0.92 * rem + 0.022 * pulse + 0.42 * e_out
            dy  =  0.28 * rem + pop_fwd - 1.10 * e_out
            rx += math.radians(-24.0 * rem)
            sc  = max(0.02, lerp(0.52, 1.0, e_in) + ov) * pop_scale * lerp(1.0, 0.88, e_out)

        ce["obj"].location = (ce["bx"] + dx, ce["by"] + dy, ce.get("bz", 0.0) + dz)
        ce["obj"].rotation_euler = (rx, ry, rz)
        ce["obj"].scale = (sc, sc, sc)

        dc, lc = ce["dim_col"], ce["lit_col"]
        ec = (lerp(dc[0], lc[0], lit), lerp(dc[1], lc[1], lit), lerp(dc[2], lc[2], lit), 1.0)
        emit_cap = min(1.55, float(ce.get("emit_cap", 1.32)))
        bsdf = ce["bsdf"]
        col_node = ce["col_node"]
        if ce["chrome"]:
            col_node.outputs[0].default_value = (0.98, 0.99, 1.0, 1.0) if lit > 0.15 else (0.76, 0.84, 0.96, 1.0)
            bsdf.inputs["Metallic"].default_value = 0.28
            bsdf.inputs["Specular IOR Level"].default_value = 0.62
            bsdf.inputs["Coat Weight"].default_value = 0.68
            bsdf.inputs["Coat Roughness"].default_value = 0.06
            bsdf.inputs["Emission Color"].default_value = (0.94, 0.97, 1.0, 1.0)
            bsdf.inputs["Emission Strength"].default_value = (lerp(0.38, 0.95, lit) * emit_cap + 0.24 * pulse) * global_fade
        elif entry["id_dark"]:
            # Pure physical matte-lacquered Ink-Navy / Wine-Crimson sculpture lit by dawn sun & AO (razor crisp against bright sky!)
            col_node.outputs[0].default_value = ec
            bsdf.inputs["Metallic"].default_value = 0.05
            bsdf.inputs["Specular IOR Level"].default_value = 0.45
            bsdf.inputs["Coat Weight"].default_value = 0.48
            bsdf.inputs["Coat Roughness"].default_value = 0.08
            bsdf.inputs["Emission Color"].default_value = ec
            bsdf.inputs["Emission Strength"].default_value = (lerp(0.0, 0.025, lit) + 0.02 * pulse) * global_fade
        elif lc[0] > 0.60 and lc[1] < 0.28:
            # Luminous Coral-Crimson Lacquer ("kimi ga" / "kirai da"): vivid readable neon-rose glow synced per syllable!
            col_node.outputs[0].default_value = ec
            bsdf.inputs["Metallic"].default_value = 0.06
            bsdf.inputs["Specular IOR Level"].default_value = 0.58
            bsdf.inputs["Coat Weight"].default_value = 0.78
            bsdf.inputs["Coat Roughness"].default_value = 0.06
            bsdf.inputs["Emission Color"].default_value = ec
            bsdf.inputs["Emission Strength"].default_value = (lerp(0.36, 1.02, lit) * emit_cap + 0.28 * pulse) * global_fade
        else:
            # High-Contrast Luminous Porcelain Night Sculpture: unmistakable Spotify-style syllable highlight over Tokyo bokeh!
            col_node.outputs[0].default_value = ec
            bsdf.inputs["Metallic"].default_value = 0.03
            bsdf.inputs["Specular IOR Level"].default_value = 0.48
            bsdf.inputs["Coat Weight"].default_value = 0.56
            bsdf.inputs["Coat Roughness"].default_value = 0.06
            bsdf.inputs["Emission Color"].default_value = ec
            bsdf.inputs["Emission Strength"].default_value = (lerp(0.34, 0.92, lit) * emit_cap + 0.26 * pulse) * global_fade
        bsdf.inputs["Alpha"].default_value = clamp01(u_in * 3.0) * global_fade

    # Smooth kinetic slide-up entrance + slide-out for Indonesian subtitle (NEVER pops statically in 1 frame!)
    u_sub_in = clamp01((t - (t0 + 0.06)) / 0.26)
    e_sub = 1.0 - pow(1.0 - u_sub_in, 3.0)
    u_id = e_sub * global_fade
    sub_dz = -0.22 * (1.0 - e_sub) + 0.14 * e_out
    if entry["id_obj"]:
        base_z = entry["id_obj"].get("base_z", entry["id_obj"].location.z)
        entry["id_obj"]["base_z"] = base_z
        entry["id_obj"].location.z = base_z + sub_dz
    if entry["sh_obj"]:
        base_zs = entry["sh_obj"].get("base_z", entry["sh_obj"].location.z)
        entry["sh_obj"]["base_z"] = base_zs
        entry["sh_obj"].location.z = base_zs + sub_dz
    if entry["id_val"]:
        entry["id_val"].outputs[0].default_value = 0.98 * u_id
    if entry["sh_val"]:
        entry["sh_val"].outputs[0].default_value = 0.98 * u_id
    return float(global_fade)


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

def animate_mv_butterflies(entries, t, t_ref=11.0):
    dt = t - t_ref
    for bf in entries:
        ph = bf["phase"]
        flap = math.radians(42.0 * math.sin(2.0 * math.pi * bf["freq"] * t + ph) + 14.0)
        bf["wl"].rotation_euler = (0.0, -flap, 0.0)
        bf["wr"].rotation_euler = (0.0,  flap, 0.0)
        bob = Vector((
            0.22 * math.sin(t * 0.9 + ph),
            0.16 * math.cos(t * 0.7 + ph * 1.3),
            0.28 * math.sin(t * 1.1 + ph * 0.7),
        ))
        bf["root"].location = bf["base"] + bf["drift"] * dt + bob
        bf["root"].rotation_euler = (
            bf["pitch"] + math.radians(8.0 * math.sin(t * 1.4 + ph)),
            math.radians(10.0 * math.cos(t * 1.1 + ph)),
            bf["yaw"] + math.radians(12.0 * math.sin(t * 0.6 + ph)),
        )


# ---------------------------------------------------------------------------
# PURE TECHNICAL COLAB T4 CYCLES GPU ENGINE + RESUME-SAFE + COMPAT HELPERS
# (Zero visual change to Request 49-50 Cycles scenes!)
# ---------------------------------------------------------------------------
def is_valid_png_file(path, min_bytes=2048):
    """Fast resume-safe PNG/JPEG check (PNG header+IEND or JPEG SOI+EOI + non-zero payload) for parallel Colab workers."""
    try:
        if not os.path.isfile(path):
            return False
        sz = os.path.getsize(path)
        if sz <= int(min_bytes):
            return False
        with open(path, "rb") as fh:
            hdr = fh.read(8)
            if hdr == b"\x89PNG\r\n\x1a\n":
                fh.seek(max(0, sz - 16))
                return b"IEND\xaeB`\x82" in fh.read(16)
            if hdr[:2] == b"\xff\xd8":
                fh.seek(max(0, sz - 16))
                return b"\xff\xd9" in fh.read(16)
        return False
    except OSError:
        return False


def apply_glare_safe(c_gl, threshold=1.50, size=7, mix=-0.54):
    """Blender 4.5.9 LTS safe FOG_GLOW parameter assignment (supports both socket & legacy attr APIs)."""
    if c_gl is None:
        return
    c_gl.glare_type = 'FOG_GLOW'
    c_gl.quality = 'HIGH'
    if "Threshold" in c_gl.inputs:
        c_gl.inputs["Threshold"].default_value = float(threshold)
        if "Size" in c_gl.inputs:
            s_f = float(size)
            c_gl.inputs["Size"].default_value = clamp01(s_f / 9.0 if s_f > 1.0 else s_f)
        if "Strength" in c_gl.inputs:
            m_f = float(mix)
            st_f = clamp01((m_f + 1.0) * 0.65) if m_f <= 0.0 else clamp01(0.65 + m_f * 0.35)
            c_gl.inputs["Strength"].default_value = st_f
    else:
        c_gl.threshold = float(threshold)
        c_gl.size = int(size)
        c_gl.mix = float(mix)


def _detect_and_enable_cycles_gpu(scene):
    """
    Auto-detects fastest Cycles GPU backend (OPTIX -> CUDA -> HIP -> ONEAPI) on Linux Colab & Windows.
    Disables CPU when a GPU is available so slow host CPUs do not bottleneck Tesla T4 / RTX GPUs.
    Falls back cleanly to CPU when no compatible GPU exists (e.g. local Intel Iris Xe probes).
    """
    prefs = bpy.context.preferences.addons.get("cycles")
    if prefs is None:
        scene.cycles.device = 'CPU'
        return "CPU", "NONE", []
    cp = prefs.preferences
    for backend in ("OPTIX", "CUDA", "HIP", "ONEAPI"):
        try:
            cp.compute_device_type = backend
            cp.get_devices()
        except Exception:
            continue
        gpu_devs = [d for d in cp.devices if d.type == backend]
        if gpu_devs:
            for d in cp.devices:
                d.use = (d.type == backend)
            scene.cycles.device = 'GPU'
            return "GPU", backend, [d.name for d in gpu_devs]
    try:
        cp.compute_device_type = 'NONE'
        cp.get_devices()
    except Exception:
        pass
    scene.cycles.device = 'CPU'
    return "CPU", "NONE", []


def configure_cycles_colab(
    scene, quality="colab_final", fps=None, res_override=None, samples_override=None,
    max_bounces=4, diffuse_bounces=2, glossy_bounces=3, transmission_bounces=4,
    transparent_max_bounces=6, volume_bounces=0, sample_clamp_indirect=8.0,
    adaptive_threshold_override=None, shutter_default=0.34,
    motion_preview_transparent_bounces=None,
):
    """
    Pure-technical Cycles GPU configurator for Google Colab Tesla T4 (16 GB VRAM) + local fallback.
    Supports ultra-fast EGL-free `motion_preview` (4 samples, denoise=OFF, compositor=OFF, skip_tex=True, JPEG q=82)
    while preserving 100% of each Act's original lighting, AgX color management, materials, and bounce counts.
    """
    q = str(quality or "colab_final").strip().lower()
    if q not in ("motion_preview", "colab_preview", "colab_final", "draft", "preview", "final"):
        q = "colab_final"

    table = {
        "motion_preview": {
            "res": (854, 480), "fps": 30, "samples": 4, "adapt": 0.150, "min_s": 4,
            "persistent": True, "mb": True, "prefilter": "FAST", "optix_denoise": False,
            "use_adaptive": False, "use_denoise": False, "use_compositor": False,
            "skip_tex": True, "file_format": "JPEG", "jpeg_quality": 82, "file_ext": ".jpg",
        },
        "colab_preview": {
            "res": (854, 480), "fps": 30, "samples": 20, "adapt": 0.055, "min_s": 8,
            "persistent": True, "mb": True, "prefilter": "FAST", "optix_denoise": True,
        },
        "colab_final": {
            "res": (1920, 1080), "fps": 60, "samples": 64, "adapt": 0.025, "min_s": 16,
            "persistent": True, "mb": True, "prefilter": "ACCURATE", "optix_denoise": False,
        },
        "draft": {
            "res": (960, 540), "fps": 24, "samples": 14, "adapt": 0.080, "min_s": 4,
            "persistent": False, "mb": False, "prefilter": "FAST", "optix_denoise": True,
        },
        "preview": {
            "res": (1280, 720), "fps": 24, "samples": 24, "adapt": 0.045, "min_s": 8,
            "persistent": False, "mb": True, "prefilter": "FAST", "optix_denoise": False,
        },
        "final": {
            "res": (1280, 720), "fps": 24, "samples": 32, "adapt": 0.032, "min_s": 10,
            "persistent": False, "mb": True, "prefilter": "ACCURATE", "optix_denoise": False,
        },
    }
    cfg = table[q]
    res_x, res_y = res_override if res_override else cfg["res"]
    eff_fps = int(fps) if fps is not None else int(cfg["fps"])
    eff_samples = int(samples_override) if samples_override is not None else int(cfg["samples"])
    eff_adapt = float(adaptive_threshold_override) if adaptive_threshold_override is not None else float(cfg["adapt"])
    use_adaptive = bool(cfg.get("use_adaptive", True))
    use_denoise = bool(cfg.get("use_denoise", True))
    use_compositor = bool(cfg.get("use_compositor", True))
    skip_tex = bool(cfg.get("skip_tex", False))
    file_format = str(cfg.get("file_format", "PNG"))
    file_ext = str(cfg.get("file_ext", ".png"))

    if q == "motion_preview":
        eff_max_b, eff_diff_b, eff_gloss_b, eff_trans_b, eff_vol_b = 1, 1, 1, 1, 0
        eff_tr_b = int(motion_preview_transparent_bounces) if motion_preview_transparent_bounces is not None else min(int(transparent_max_bounces), 8)
    else:
        eff_max_b = int(max_bounces)
        eff_diff_b = int(diffuse_bounces)
        eff_gloss_b = int(glossy_bounces)
        eff_trans_b = int(transmission_bounces)
        eff_tr_b = int(transparent_max_bounces)
        eff_vol_b = int(volume_bounces)

    scene.render.engine = 'CYCLES'
    dev_mode, backend, gpu_names = _detect_and_enable_cycles_gpu(scene)

    c = scene.cycles
    c.samples = eff_samples
    c.use_adaptive_sampling = use_adaptive
    c.adaptive_threshold = eff_adapt
    if hasattr(c, "adaptive_min_samples"):
        c.adaptive_min_samples = min(eff_samples, int(cfg["min_s"]))
    c.use_denoising = use_denoise
    # Permanently lock OPENIMAGEDENOISE + GPU acceleration on Tesla T4 (OptiX denoiser fails on Colab driver!)
    c.denoiser = 'OPENIMAGEDENOISE'
    try:
        c.denoising_input_passes = 'RGB_ALBEDO_NORMAL'
    except Exception:
        pass
    try:
        c.denoising_prefilter = cfg["prefilter"]
    except Exception:
        pass
    oidn_gpu = False
    if hasattr(c, "denoising_use_gpu"):
        try:
            c.denoising_use_gpu = (dev_mode == "GPU") and use_denoise
            oidn_gpu = bool(c.denoising_use_gpu)
        except Exception:
            oidn_gpu = False
    if hasattr(c, "use_auto_tile"):
        c.use_auto_tile = False

    c.max_bounces = eff_max_b
    c.diffuse_bounces = eff_diff_b
    c.glossy_bounces = eff_gloss_b
    c.transmission_bounces = eff_trans_b
    c.transparent_max_bounces = eff_tr_b
    c.volume_bounces = eff_vol_b
    c.caustics_reflective = False
    c.caustics_refractive = False
    c.sample_clamp_direct = 10.0
    c.sample_clamp_indirect = float(sample_clamp_indirect)

    scene.render.use_persistent_data = bool(cfg["persistent"]) and (dev_mode == "GPU")
    comp_dev = "OFF"
    if use_compositor and hasattr(scene.render, "compositor_device"):
        try:
            scene.render.compositor_device = 'GPU' if (dev_mode == "GPU") else 'CPU'
            comp_dev = str(scene.render.compositor_device)
        except Exception:
            comp_dev = "CPU"
    scene.render.threads_mode = 'AUTO'
    scene.render.resolution_x = int(res_x)
    scene.render.resolution_y = int(res_y)
    scene.render.resolution_percentage = 100
    scene.render.fps = eff_fps
    scene.render.image_settings.file_format = file_format
    scene.render.image_settings.color_mode = 'RGB'
    if file_format == 'JPEG':
        scene.render.image_settings.quality = int(cfg.get("jpeg_quality", 82))
    else:
        scene.render.image_settings.compression = 15
    scene.render.use_motion_blur = bool(cfg["mb"])
    scene.render.motion_blur_shutter = float(shutter_default)

    dev_str = f"{dev_mode}:{backend}({','.join(gpu_names)})" if gpu_names else "CPU"
    print(
        f"[RENDER_CFG] engine=CYCLES device={dev_str} quality={q} res={res_x}x{res_y} fmt={file_format} "
        f"samples={eff_samples} adapt={eff_adapt:.3f}({use_adaptive}) denoiser={c.denoiser if use_denoise else 'OFF'}(gpu={oidn_gpu}) comp_dev={comp_dev} fps={eff_fps} "
        f"bounces={eff_max_b}/{eff_diff_b}/{eff_gloss_b}/{eff_trans_b}/{eff_tr_b}/vol={eff_vol_b} "
        f"mb={'ON' if cfg['mb'] else 'OFF'} skip_tex={skip_tex} persistent_data={scene.render.use_persistent_data}",
        flush=True,
    )
    return {
        "engine": "cycles",
        "device": dev_mode,
        "backend": backend,
        "quality": q,
        "res_x": int(res_x),
        "res_y": int(res_y),
        "fps": eff_fps,
        "samples": eff_samples,
        "allow_motion_blur": bool(cfg["mb"]),
        "shutter": float(shutter_default),
        "use_compositor": use_compositor,
        "skip_tex": skip_tex,
        "file_format": file_format,
        "file_ext": file_ext,
    }


def swap_image_node_file(tex_node, fp, colorspace='sRGB'):
    """Swaps dynamic per-frame texture cleanly while freeing old buffers."""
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
    """Removes zero-user image datablocks to prevent memory growth across long chunks."""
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


# ---------------------------------------------------------------------------
# ACT IV COMPATIBILITY HELPERS (Preserves act4_world.py & render_act4.py)
# ---------------------------------------------------------------------------
def clamp_roll_rad(t, roll_rad):
    lim = 0.4363 if (47.50 <= t <= 49.50) else 0.2094
    return max(-lim, min(lim, float(roll_rad)))


def clamp_roll_deg(t, roll_deg):
    return math.degrees(clamp_roll_rad(t, math.radians(roll_deg)))


def add_reflection_plane(name, col, location, size_x, size_y, parent=None, influence_dist=2.8, rot_euler=(0.0, 0.0, 0.0)):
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


def enforce_eevee_no_dither(scene=None):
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
    return converted


def bake_audio_bass_driver(scene, col, wav_path, fps, t_offset_sec=0.0, low=30.0, high=140.0):
    emp = bpy.data.objects.new("Audio_Bass_Driver", None)
    link_obj(emp, col)
    emp.location = (0.0, 0.0, 0.0)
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
    peak = 0.25
    if fcurve is not None:
        samples = [max(0.0, fcurve.evaluate(f)) for f in range(0, max(24, scene.frame_end + 1), 2)]
        if samples:
            peak = max(0.08, max(samples))

    def get_bass_norm(fr):
        return 0.0 if fcurve is None else clamp01(max(0.0, fcurve.evaluate(fr)) / peak)

    def get_bass_mult(fr, low_boost=0.12, high_boost=0.18):
        v = get_bass_norm(fr)
        if v < 0.12:
            return 1.0 + v * 0.25
        u = clamp01((v - 0.12) / 0.88)
        return 1.0 + lerp(low_boost, high_boost, u)

    return {"obj": emp, "fcurve": fcurve, "peak": peak, "norm": get_bass_norm, "mult": get_bass_mult}


def get_object_world_bbox_center(obj_root):
    pts = []
    def _rec(o):
        if o.type == 'MESH' and o.data and len(o.data.vertices) > 0:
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
    if bbox_width <= 0.05:
        return max(min_fstop, 1.4)
    width_factor = clamp01((bbox_width - 2.2) / 4.0)
    lens_factor  = clamp01((lens_mm - 28.0) / 30.0)
    fstop = min_fstop + 0.55 * width_factor + 0.45 * lens_factor
    return max(min_fstop, min(max_fstop, fstop))


def setup_cinema_camera_fcurves(
    cam_obj, cam_data, pos_keys, look_keys, roll_keys, lens_keys,
    fps, t_start, total_frames, focus_dist_fn,
    hold_windows=None, noise_ranges=None, cut_times=None, extra_sample_times=None,
    floor_z_min=None, motion_style='speed_graph',
):
    hold_windows = hold_windows or []
    noise_ranges = noise_ranges or []
    cut_times = set(round(ct, 3) for ct in (cut_times or []))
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

    frame_times = {}
    for tk in sorted(dense_t):
        fr = max(0, min(total_frames, int(round((tk - t_start) * fps))))
        is_cut_key = any(abs(tk - ct) < 0.015 for ct in cut_times)
        if fr not in frame_times:
            frame_times[fr] = tk
        elif not is_cut_key:
            frame_times[fr] = max(frame_times[fr], tk)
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

    if cam_obj.animation_data:
        cam_obj.animation_data_clear()
    if cam_data.animation_data:
        cam_data.animation_data_clear()

    prev_eul = None
    for fr in sorted(frame_times.keys()):
        t = frame_times[fr]
        pos = eval_keyed_spline(pos_keys, t, vec=True)
        if floor_z_min is not None and pos.z < floor_z_min:
            pos.z = float(floor_z_min)
        look = eval_keyed_spline(look_keys, t, vec=True)
        roll = clamp_roll_rad(t, math.radians(eval_keyed_spline(roll_keys, t, vec=False)))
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

    for anim_owner in (cam_obj, cam_data):
        if not anim_owner.animation_data or not anim_owner.animation_data.action:
            continue
        for fc in anim_owner.animation_data.action.fcurves:
            kps = fc.keyframe_points
            n_kp = len(kps)
            for idx_k, kp in enumerate(kps):
                fr_k = int(round(kp.co.x))
                if fr_k in cut_frames and idx_k + 1 < n_kp and (kps[idx_k + 1].co.x - kp.co.x) <= max(3.0, 0.14 * fps):
                    kp.interpolation = 'CONSTANT'
                    continue
                kp.interpolation = 'BEZIER'
                kp.handle_left_type = 'FREE'
                kp.handle_right_type = 'FREE'
                dt_l = (kp.co.x - kps[idx_k - 1].co.x) if idx_k > 0 else 4.0
                dt_r = (kps[idx_k + 1].co.x - kp.co.x) if idx_k + 1 < n_kp else 4.0
                if 0 < idx_k < n_kp - 1:
                    prev_kp, next_kp = kps[idx_k - 1], kps[idx_k + 1]
                    if int(round(prev_kp.co.x)) in cut_frames or (fr_k in cut_frames):
                        slope = 0.0
                    else:
                        s_l = (kp.co.y - prev_kp.co.y) / max(1e-4, kp.co.x - prev_kp.co.x)
                        s_r = (next_kp.co.y - kp.co.y) / max(1e-4, next_kp.co.x - kp.co.x)
                        slope = 0.0 if (s_l * s_r <= 0.0) else ((2.0 * s_l * s_r) / (s_l + s_r))
                elif idx_k == 0 and n_kp > 1 and (fr_k not in cut_frames):
                    slope = (kps[1].co.y - kp.co.y) / max(1e-4, kps[1].co.x - kp.co.x)
                elif idx_k == n_kp - 1 and n_kp > 1 and int(round(kps[idx_k - 1].co.x)) not in cut_frames:
                    slope = (kp.co.y - kps[idx_k - 1].co.y) / max(1e-4, kp.co.x - kps[idx_k - 1].co.x)
                else:
                    slope = 0.0
                kp.handle_left  = (kp.co.x - 0.3333 * dt_l, kp.co.y - slope * 0.3333 * dt_l)
                kp.handle_right = (kp.co.x + 0.3333 * dt_r, kp.co.y + slope * 0.3333 * dt_r)
            fc.update()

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
    anchor = bpy.data.objects.new("Cam_Focus_Anchor", None)
    anchor.empty_display_type = 'SPHERE'
    anchor.empty_display_size = 0.25
    link_obj(anchor, col)
    for tk, pos_v, interp_mode in anchor_keys:
        fr = max(0, min(total_frames, int(round((tk - t_start) * fps))))
        anchor.location = Vector(pos_v)
        anchor.keyframe_insert("location", frame=fr)
    if anchor.animation_data and anchor.animation_data.action:
        cut_frs = {max(0, min(total_frames, int(round((tk - t_start) * fps)))) for tk, _, m in anchor_keys if m == 'cut'}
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


def build_subtitle_2d_compositor(scene, sub_dir, sub_keys,
                                 glare_threshold=1.50, glare_size=7, glare_mix=-0.54,
                                 enable_light_wrap=False):
    scene.use_nodes = True
    cnt = scene.node_tree
    cnt.nodes.clear()
    c_rl = cnt.nodes.new("CompositorNodeRLayers")
    img_stream = c_rl.outputs["Image"]
    c_gl = cnt.nodes.new("CompositorNodeGlare")
    is_eevee = (scene.render.engine == 'BLENDER_EEVEE_NEXT')
    apply_glare_safe(
        c_gl,
        threshold=(max(0.85, glare_threshold - 0.32) if is_eevee else glare_threshold),
        size=glare_size,
        mix=(min(-0.26, glare_mix + 0.16) if is_eevee else glare_mix),
    )
    cnt.links.new(img_stream, c_gl.inputs["Image"])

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

    c_sub_gain = cnt.nodes.new("CompositorNodeColorBalance")
    c_sub_gain.correction_method = 'LIFT_GAMMA_GAIN'
    c_sub_gain.gain = (2.8, 2.8, 2.8)
    cnt.links.new(c_sub_sc.outputs["Image"], c_sub_gain.inputs["Image"])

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

    sc_bw = cnt.nodes.new("CompositorNodeRGBToBW")
    cnt.links.new(c_gl.outputs["Image"], sc_bw.inputs["Image"])
    sc_gluma = cnt.nodes.new("CompositorNodeMath"); sc_gluma.operation = 'MULTIPLY'
    cnt.links.new(sc_bw.outputs["Val"], sc_gluma.inputs[0])
    cnt.links.new(sc_mask.outputs["Value"], sc_gluma.inputs[1])
    sc_den = cnt.nodes.new("CompositorNodeMath"); sc_den.operation = 'MULTIPLY_ADD'
    sc_den.inputs[1].default_value = 1.85; sc_den.inputs[2].default_value = 1.0
    cnt.links.new(sc_gluma.outputs["Value"], sc_den.inputs[0])
    sc_att = cnt.nodes.new("CompositorNodeMath"); sc_att.operation = 'DIVIDE'; sc_att.use_clamp = True
    sc_att.inputs[0].default_value = 1.0
    cnt.links.new(sc_den.outputs["Value"], sc_att.inputs[1])
    sc_stage1 = cnt.nodes.new("CompositorNodeMixRGB"); sc_stage1.blend_type = 'MULTIPLY'
    sc_stage1.inputs["Fac"].default_value = 1.0
    cnt.links.new(c_gl.outputs["Image"], sc_stage1.inputs[1])
    cnt.links.new(sc_att.outputs["Value"], sc_stage1.inputs[2])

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
        apply_glare_safe(
            c_gl,
            threshold=threshold if threshold is not None else glare_threshold,
            size=size if size is not None else glare_size,
            mix=mix if mix is not None else glare_mix,
        )

    def set_light_wrap(strength=0.0, tint_rgb=None):
        pass

    return {"glare": c_gl, "set_subtitle": set_subtitle, "set_glare": set_glare, "set_light_wrap": set_light_wrap}


def configure_render_engine(scene, engine="cycles", preset="final",
                            res_override=None, samples_override=None, fps=60,
                            quality=None):
    """Unified engine helper for Act IV compatibility (supports Cycles GPU primary + EEVEE Next fallback)."""
    eng = str(engine or "cycles").strip().lower()
    mode_key = str(quality or preset or "colab_final").strip().lower()
    if mode_key not in ("motion_preview", "colab_preview", "colab_final", "draft", "preview", "final"):
        mode_key = "colab_final"
    if eng == "cycles" or mode_key == "motion_preview":
        return configure_cycles_colab(
            scene, quality=mode_key, fps=fps, res_override=res_override, samples_override=samples_override,
            max_bounces=4, diffuse_bounces=2, glossy_bounces=3, transmission_bounces=4,
            transparent_max_bounces=6, volume_bounces=0, sample_clamp_indirect=8.0,
        )
    res_map = {"colab_preview": (854, 480), "colab_final": (1920, 1080), "draft": (960, 540), "preview": (1280, 720), "final": (1280, 720)}
    smp_map = {"colab_preview": 10, "colab_final": 40, "draft": 8, "preview": 12, "final": 14}
    res_x, res_y = res_override if res_override else res_map[mode_key]
    samples = int(samples_override) if samples_override is not None else smp_map[mode_key]
    allow_mb = mode_key in ("colab_preview", "colab_final")
    scene.render.engine = 'BLENDER_EEVEE_NEXT'
    scene.render.resolution_x = int(res_x)
    scene.render.resolution_y = int(res_y)
    scene.render.resolution_percentage = 100
    scene.render.fps = int(fps)
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGB'
    scene.render.image_settings.compression = 15
    scene.render.use_motion_blur = allow_mb
    scene.render.motion_blur_shutter = 0.42
    scene.render.use_persistent_data = allow_mb
    scene.eevee.taa_render_samples = samples
    scene.eevee.use_raytracing = allow_mb
    print(f"[RENDER_CFG] engine=BLENDER_EEVEE_NEXT quality={mode_key} res={res_x}x{res_y} samples={samples} fps={fps}", flush=True)
    return {"engine": "eevee", "quality": mode_key, "res_x": int(res_x), "res_y": int(res_y), "samples": samples, "allow_motion_blur": allow_mb, "shutter": 0.42}
