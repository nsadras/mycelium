import { useEffect, useRef } from 'react';

interface Spore {
  x: number;
  y: number;
  vx: number;
  vy: number;
  baseVx: number;
  baseVy: number;
  radius: number;
  color: string;
  alpha: number;
  pulseSpeed: number;
  pulsePhase: number;
}

// Mount once in the isolated app shell; opaque reading surfaces cover this layer.
export default function SporeBackground() {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    const shell = canvas.parentElement;
    if (!ctx || !shell) return;

    const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
    let frame = 0;
    let previousTime = 0;
    let width = 0;
    let height = 0;
    let spores: Spore[] = [];
    let mouse = { x: -1000, y: -1000 };

    const moveMouse = (event: MouseEvent) => {
      const bounds = canvas.getBoundingClientRect();
      mouse = { x: event.clientX - bounds.left, y: event.clientY - bounds.top };
    };
    const leaveMouse = () => { mouse = { x: -1000, y: -1000 }; };
    shell.addEventListener('mousemove', moveMouse);
    shell.addEventListener('mouseleave', leaveMouse);

    const draw = (time: number) => {
      const elapsed = previousTime ? Math.min((time - previousTime) / 1000, 0.05) : 0;
      const steps = elapsed * 60;
      const friction = Math.pow(0.94, steps);
      previousTime = time;
      ctx.clearRect(0, 0, width, height);
      for (const spore of spores) {
        const dx = spore.x - mouse.x;
        const dy = spore.y - mouse.y;
        const distance = Math.hypot(dx, dy);
        if (distance < 160) {
          const force = (160 - distance) / 160;
          const angle = Math.atan2(dy, dx);
          spore.vx += Math.cos(angle) * force * 0.65 * steps;
          spore.vy += Math.sin(angle) * force * 0.65 * steps;
        }
        spore.vx *= friction;
        spore.vy *= friction;
        spore.vx += (spore.baseVx - spore.vx) * (1 - friction);
        spore.vy += (spore.baseVy - spore.vy) * (1 - friction);
        spore.x += spore.vx * steps;
        spore.y += spore.vy * steps;
        spore.pulsePhase += spore.pulseSpeed * steps;
        if (spore.x < -10) spore.x = width + 10;
        else if (spore.x > width + 10) spore.x = -10;
        if (spore.y < -10) spore.y = height + 10;
        else if (spore.y > height + 10) spore.y = -10;

        const alpha = Math.max(0.08, Math.min(0.65, spore.alpha + Math.sin(spore.pulsePhase) * 0.08));
        ctx.fillStyle = `rgba(${spore.color}, ${alpha})`;
        ctx.shadowColor = ctx.fillStyle;
        ctx.shadowBlur = 7;
        ctx.beginPath();
        ctx.arc(spore.x, spore.y, spore.radius, 0, Math.PI * 2);
        ctx.fill();
      }
      if (!reducedMotion.matches) frame = requestAnimationFrame(draw);
    };

    const resize = () => {
      cancelAnimationFrame(frame);
      const bounds = canvas.getBoundingClientRect();
      width = bounds.width;
      height = bounds.height;
      const scale = window.devicePixelRatio;
      canvas.width = Math.round(width * scale);
      canvas.height = Math.round(height * scale);
      ctx.setTransform(scale, 0, 0, scale, 0, 0);
      // Preserve visible density now that the field spans the entire app.
      spores = Array.from({ length: Math.floor(width * height / 14000) }, () => {
        const baseVx = (Math.random() - 0.5) * 0.28;
        const baseVy = (Math.random() - 0.5) * 0.28;
        return {
          x: Math.random() * width,
          y: Math.random() * height,
          vx: baseVx,
          vy: baseVy,
          baseVx,
          baseVy,
          radius: Math.random() * 1.8 + 1.2,
          color: Math.random() < 0.72 ? '16, 185, 129' : '192, 132, 252',
          alpha: Math.random() * 0.35 + 0.15,
          pulseSpeed: Math.random() * 0.015 + 0.005,
          pulsePhase: Math.random() * Math.PI * 2,
        };
      });
      previousTime = 0;
      draw(performance.now());
    };

    const observer = new ResizeObserver(resize);
    observer.observe(canvas);
    reducedMotion.addEventListener('change', resize);
    resize();
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
      reducedMotion.removeEventListener('change', resize);
      shell.removeEventListener('mousemove', moveMouse);
      shell.removeEventListener('mouseleave', leaveMouse);
    };
  }, []);

  return <canvas ref={canvasRef} aria-hidden="true" className="pointer-events-none absolute inset-0 -z-10 h-full w-full" />;
}
