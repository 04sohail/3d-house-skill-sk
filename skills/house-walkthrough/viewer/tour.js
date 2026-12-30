// A guided visit: walk through real doorways at a person's pace, stop in each room and look around.
const SPEED = 1.1; // metres per second, an unhurried indoor walk

// info.route: {start: [x, z]}, {walk: [[x, z], ...]} or {say: caption, look: [[x, z], ...]}, in scene metres
export function createTour(info, onCaption, onStep) {
  const route = info.route;
  const world = ([x, z]) => ({ x, z });
  const s = { i: 0, leg: 0, t: 0, travelled: 0, active: false };
  const turn = (from, to, k) => from + Math.atan2(Math.sin(to - from), Math.cos(to - from)) * k;

  return {
    world,
    route,
    get active() { return s.active; },
    start(view) {
      Object.assign(s, { i: 1, leg: 0, t: 0, travelled: 0, active: true });
      Object.assign(view, world(route[0].start), { pitch: -0.08 });
      const [a, b] = [world(route[0].start), world(route[1].look[0])];
      view.yaw = Math.atan2(b.x - a.x, b.z - a.z);
    },
    stop() { s.active = false; onCaption(''); },
    update(view, dt) {
      const step = route[s.i];
      if (!step) { this.stop(); return; }
      let target;
      if (step.walk) {
        onCaption('');
        const p = world(step.walk[s.leg]);
        const dx = p.x - view.x, dz = p.z - view.z, left = Math.hypot(dx, dz);
        const heading = left > 0.01 ? Math.atan2(dx, dz) : view.yaw;
        const off = Math.abs(Math.atan2(Math.sin(heading - view.yaw), Math.cos(heading - view.yaw)));
        view.yaw = turn(view.yaw, heading, Math.min(1, dt * 3.2));
        view.pitch += (-0.1 - view.pitch) * Math.min(1, dt * 2);
        // slow down while turning, as a person does in a doorway
        const move = Math.min(left, SPEED * dt * Math.max(0.15, 1 - off));
        if (left > 0.01) { view.x += (dx / left) * move; view.z += (dz / left) * move; onStep(move); }
        if (left - move < 0.02 && ++s.leg >= step.walk.length) { s.i++; s.leg = 0; s.t = 0; }
        return;
      }
      s.t += dt;
      onCaption(step.say);
      const each = 2.6;
      const k = Math.min(step.look.length - 1, Math.floor(s.t / each));
      target = world(step.look[k]);
      view.yaw = turn(view.yaw, Math.atan2(target.x - view.x, target.z - view.z), Math.min(1, dt * 1.5));
      view.pitch += ((step.pitch ?? -0.12) - view.pitch) * Math.min(1, dt * 1.5);
      if (s.t > each * step.look.length) { s.i++; s.leg = 0; s.t = 0; }
    },
  };
}
