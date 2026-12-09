(() => {
  'use strict';

  const header = document.querySelector('header');
  if (header) {
    let scheduled = false;
    const updateHeader = () => {
      header.classList.toggle('hana-motion-scrolled', window.scrollY > 12);
      scheduled = false;
    };
    updateHeader();
    window.addEventListener('scroll', () => {
      if (!scheduled) {
        scheduled = true;
        window.requestAnimationFrame(updateHeader);
      }
    }, { passive: true });
  }

  if (typeof window.matchMedia !== 'function') return;
  const reduce = window.matchMedia('(prefers-reduced-motion: reduce)');
  let observer;
  const revealed = new WeakSet();

  function configureReveal() {
    if (observer) observer.disconnect();
    if (reduce.matches || typeof window.IntersectionObserver !== 'function') return;

    let targets = document.querySelectorAll('[data-motion-reveal]');
    if (!targets.length) {
      targets = document.querySelectorAll('#programs > .section-heading, #journal > .section-heading');
    }
    observer = new IntersectionObserver(entries => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        observer.unobserve(entry.target);
        revealed.add(entry.target);
        entry.target.classList.add('hana-motion-entered');
      }
    }, { rootMargin: '0px 0px -16px 0px' });

    for (const target of targets) {
      if (revealed.has(target) || target.closest('.hero')) continue;
      const { top } = target.getBoundingClientRect();
      // Never animate content already in or above the viewport, including anchor loads.
      if (top < window.innerHeight) {
        revealed.add(target);
        continue;
      }
      observer.observe(target);
    }
  }

  const programGrid = document.querySelector('#program-grid');
  if (programGrid) {
    let updateFrame = 0;
    programGrid.addEventListener('hana:programs-updated', () => {
      programGrid.classList.remove('hana-motion-updated');
      if (updateFrame) window.cancelAnimationFrame(updateFrame);
      if (!reduce.matches) {
        updateFrame = window.requestAnimationFrame(() => {
          updateFrame = 0;
          if (!reduce.matches) programGrid.classList.add('hana-motion-updated');
        });
      }
    });
  }

  function refreshPreference() {
    if (reduce.matches) {
      document.querySelectorAll('.hana-motion-entered, .hana-motion-updated').forEach(item => {
        item.classList.remove('hana-motion-entered', 'hana-motion-updated');
      });
    }
    configureReveal();
  }

  if (typeof reduce.addEventListener === 'function') {
    reduce.addEventListener('change', refreshPreference);
  } else if (typeof reduce.addListener === 'function') {
    reduce.addListener(refreshPreference);
  }

  configureReveal();
})();
