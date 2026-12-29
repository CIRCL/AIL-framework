// Regular and compact toolbars in the same scope share a blur level and a temporary lens.
let source;
let lens;

function visibilityScope(element) {
    return element.closest('ail-screenshot-preview, .domain-card-results, .chat-viewer, .vanity-results') || document.body;
}

function watchPreview(image) {
    function showFallback() {
        const preview = image.closest('ail-screenshot-preview');
        if (preview) {
            const fallback = preview.querySelector('.image-preview-fallback');
            fallback.hidden = false;
            preview.replaceWith(fallback);
            return;
        }
        const link = image.closest('.shot');
        if (link) {
            const message = document.createElement('div');
            message.className = 'no-screenshot';
            message.textContent = 'Screenshot unavailable';
            link.replaceWith(message);
        } else {
            const fallback = image.parentElement.querySelector('.image-preview-fallback, .obj-avatar-fallback');
            fallback.hidden = false;
            image.remove();
        }
    }

    if (image.complete && !image.naturalWidth && image.currentSrc) {
        showFallback();
    } else {
        image.addEventListener('error', showFallback, {once: true});
    }
}

function clearLens() {
    lens?.remove();
    lens = null;
    source = null;
}

function showLens(event) {
    const scope = visibilityScope(event.target);
    if (!scope.classList.contains('image-spotlight-active')) {
        return;
    }
    let image = event.target;
    if (image instanceof HTMLAreaElement) {
        // OCR text is an image map. Preserve its native tooltips and hit testing.
        image = scope.querySelector(`img[usemap="#${CSS.escape(image.parentElement.name)}"]`);
    }
    if (!image?.matches('img.object_image, img[data-screenshot]') || !image.naturalWidth) {
        clearLens();
        return;
    }
    if (image !== source) {
        clearLens();
        const style = getComputedStyle(image);
        if (style.visibility !== 'visible' || style.filter === 'none' || style.filter === 'blur(0px)') {
            return;
        }
        // Keep the original filtered, clickable and in charge of layout. Only the hovered image gets a copy.
        source = image;
        lens = new Image();
        lens.alt = '';
        lens.className = 'image-spotlight-lens';
        lens.src = image.currentSrc;
        lens.style.filter = 'none';
        lens.style.borderRadius = style.borderRadius;
        lens.style.objectFit = style.objectFit;
        lens.style.objectPosition = style.objectPosition;
        lens.style.left = `${image.offsetLeft + image.clientLeft}px`;
        lens.style.top = `${image.offsetTop + image.clientTop}px`;
        lens.style.width = `${image.clientWidth}px`;
        lens.style.height = `${image.clientHeight}px`;
    }
    const box = image.getBoundingClientRect();
    const x = event.clientX - box.left - image.clientLeft;
    const y = event.clientY - box.top - image.clientTop;
    const radius = Math.min(90, image.clientWidth / 3, image.clientHeight / 3);
    const circle = `${radius}px at ${x}px ${y}px`;
    lens.style.clipPath = `circle(${circle})`;
    lens.style.maskImage = `radial-gradient(circle ${circle}, black 70%, transparent)`;
    if (!lens.isConnected) {
        image.after(lens);
    }
}

function setupVisibility(scope) {
    // A screenshot in the object details has its own controls, separate from the graph.
    function controls(selector) {
        return Array.from(scope.querySelectorAll(selector)).filter(element => visibilityScope(element) === scope);
    }

    const sliders = controls('[data-image-controls] input[type="range"]');
    const slider = sliders[0];
    const presets = controls('[data-image-controls] [data-blur]');
    const spotlightButtons = controls('[data-image-spotlight]');
    const storageKey = scope.dataset.screenshotStorage;
    const screenshot = scope.matches('ail-screenshot-preview') ? scope.querySelector('img[data-screenshot]') : null;
    const reveal = screenshot && scope.querySelector('.sensitive-image-warning input');
    const placeholder = screenshot && scope.querySelector('.screenshot-placeholder');
    let safeVisibility = slider?.defaultValue;
    let sensitive = false;
    let warningDismissed = false;
    let active = false;

    function renderVisibility(value) {
        const blur = Math.round((Number(slider.max) - Number(value)) * 10) / 10;
        scope.style.setProperty('--object-image-blur', blur + 'px');
        if (slider.hasAttribute('data-screenshot-slider')) {
            scope.dataset.screenshotVisibility = value;
        }
        // The warning covers the screenshot independently of its blur. Spotlight lifts it temporarily.
        const hidden = screenshot && !active && (sensitive ? !warningDismissed : value === slider.min);
        if (screenshot) {
            screenshot.hidden = hidden;
            if (placeholder) {
                placeholder.hidden = sensitive || !hidden;
            }
            if (reveal) {
                reveal.checked = sensitive && !hidden;
                if (hidden) {
                    // Show the warning tags first again after scrolling through a long list.
                    scope.querySelector('.sensitive-image-tags')?.scrollTo(0, 0);
                }
            }
        }
        const label = blur === 0 && !hidden ? 'Images revealed' : blur + ' pixel blur';
        sliders.forEach(input => {
            input.value = value;
            input.setAttribute('aria-valuetext', hidden ? 'Screenshot hidden, ' + label : label);
        });
        presets.forEach(button => {
            let pressed = button.dataset.blur === value;
            if (screenshot) {
                pressed = button.dataset.blur === slider.min ? hidden : pressed && !hidden && !active;
            }
            button.setAttribute('aria-pressed', String(pressed));
        });
    }

    function changeVisibility(value) {
        renderVisibility(value);
        if (value === slider.min || value === slider.max) {
            setSpotlight(false);
        }
        // A choice made for a sensitive screenshot applies only to that selection.
        if (sensitive) {
            return;
        }
        safeVisibility = value;
        if (storageKey) {
            try {
                sessionStorage.setItem(storageKey, value);
            } catch (error) {
                // The controls also work when browser storage is unavailable.
            }
        }
    }

    function resetSelection() {
        sensitive = scope.dataset.screenshotSensitive === 'true';
        warningDismissed = false;
        setSpotlight(false);
        renderVisibility(sensitive ? slider.min : safeVisibility);
    }

    function setSpotlight(enabled) {
        clearLens();
        active = enabled;
        if (screenshot) {
            renderVisibility(slider.value);
        }
        scope.classList.toggle('image-spotlight-active', active);
        spotlightButtons.forEach(button => {
            button.setAttribute('aria-pressed', String(active));
        });
    }

    function toggleSpotlight() {
        if (active) {
            setSpotlight(false);
            return;
        }
        // AIL hides some screenshot cards entirely at minimum visibility.
        const cards = scope.matches('.domain-card-results') && !screenshot;
        if (slider && (slider.value === slider.max || (cards && slider.value === slider.min))) {
            changeVisibility(cards ? slider.defaultValue : slider.min);
        }
        if (scope.querySelector('.chat-full-image.chat-reveal-image:not(.sensitive-image)')) {
            scope.querySelector('[data-chat-reveal]').click();
        }
        setSpotlight(true);
    }

    if (slider) {
        if (storageKey) {
            try {
                const saved = sessionStorage.getItem(storageKey);
                if (saved?.trim() && Number(saved) >= Number(slider.min) && Number(saved) <= Number(slider.max)) {
                    slider.value = saved;
                    safeVisibility = slider.value;
                }
            } catch (error) {
                // Keep the default blur when browser storage is unavailable.
            }
        }
        sliders.forEach(input => {
            input.addEventListener('input', () => {
                changeVisibility(input.value);
            });
        });
        presets.forEach(button => {
            button.addEventListener('click', () => {
                if (sensitive) {
                    const wasDismissed = warningDismissed;
                    warningDismissed = button.dataset.blur === slider.max;
                    if (warningDismissed && !wasDismissed) {
                        // First reveal at the current blur. Only a second Reveal removes it.
                        setSpotlight(false);
                        return;
                    }
                }
                changeVisibility(button.dataset.blur);
            });
        });
        if (reveal) {
            reveal.addEventListener('change', () => {
                warningDismissed = reveal.checked;
                setSpotlight(false);
            });
        }
        scope.addEventListener('screenshotselectionchange', resetSelection);
        resetSelection();
    }

    spotlightButtons.forEach(button => {
        // Never insert an unmasked copy on browsers without circular clipping.
        button.disabled = !CSS.supports('clip-path', 'circle(1px)');
        button.addEventListener('click', toggleSpotlight);
    });
    scope.addEventListener('click', event => {
        if (event.target.closest('[data-chat-reveal], [data-chat-hide]')) {
            setSpotlight(false);
        }
    });
    scope.addEventListener('input', clearLens);
    scope.addEventListener('keydown', event => {
        if (active && event.key === 'Escape' && visibilityScope(event.target) === scope) {
            setSpotlight(false);
        }
    });
}

// A modal can insert a new item after the page module has already run.
customElements.define('ail-screenshot-preview', class extends HTMLElement {
    connectedCallback() {
        if (!this.initialized) {
            this.initialized = true;
            setupVisibility(this);
            // Selectable previews handle load errors without replacing their controls.
            if (this.querySelector('.image-preview-fallback')) {
                watchPreview(this.querySelector('img[data-screenshot]'));
            }
        }
    }
});

const scopes = new Set();
document.querySelectorAll('[data-image-spotlight]').forEach(button => {
    const scope = visibilityScope(button);
    if (!scope.matches('ail-screenshot-preview')) {
        scopes.add(scope);
    }
});
scopes.forEach(setupVisibility);
document.querySelectorAll('.shot img[data-screenshot], .image-preview-wrap img, .obj-avatar-wrap img').forEach(watchPreview);
document.addEventListener('pointermove', showLens);
document.addEventListener('pointerdown', showLens);
document.addEventListener('pointerout', clearLens);
document.addEventListener('pointercancel', clearLens);
window.addEventListener('scroll', clearLens, true);
window.addEventListener('resize', clearLens);
window.addEventListener('blur', clearLens);
