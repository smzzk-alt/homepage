import { Euler, Vector3 } from './vendor/three/geometry.js';

const canvas = document.querySelector('.flight canvas');
const hero = document.querySelector('.hero');
const context = canvas?.getContext('2d');

if (hero && context) {
  // Model both wings and the folded spine. Project only on input, with no idle render loop.
  const nose = new Vector3(83, -35, 0);
  const left = new Vector3(-80, -18, 14);
  const spine = new Vector3(-44, 13, 6);
  const crease = new Vector3(-42, 47, -26);
  const fold = new Vector3(-19, 23, 8);
  const right = new Vector3(15, 66, 25);
  const faces = [
    [left, nose, spine, '#46a789'],
    [spine, nose, crease, '#126553'],
    [crease, nose, fold, '#0f453e'],
    [fold, nose, right, '#77c5aa'],
  ];
  const rotation = new Euler();

  function draw(x, y) {
    rotation.set(y * 0.32, x * 0.42, -0.07 + y * 0.11);
    context.clearRect(0, 0, canvas.width, canvas.height);
    for (const [a, b, c, color] of faces) {
      context.beginPath();
      for (const point of [a, b, c]) {
        const p = point.clone().applyEuler(rotation);
        const scale = 460 / (460 - p.z);
        context.lineTo(100 + p.x * scale, 74 + p.y * scale);
      }
      context.closePath();
      context.strokeStyle = context.fillStyle = color;
      context.fill();
      context.stroke();
    }
  }

  const motion = window.matchMedia('(prefers-reduced-motion: no-preference) and (pointer: fine)');
  let frame;
  function reset() {
    cancelAnimationFrame(frame);
    draw(0, 0);
  }
  hero.addEventListener('pointermove', event => {
    if (!motion.matches || event.pointerType === 'touch') return;
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => {
      const { left, top, width, height } = hero.getBoundingClientRect();
      draw(2 * (event.clientX - left) / width - 1, 2 * (event.clientY - top) / height - 1);
    });
  }, { passive: true });
  hero.addEventListener('pointerleave', reset);
  motion.addEventListener('change', reset);
  reset();
}
