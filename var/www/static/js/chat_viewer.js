'use strict';

(() => {
    const viewer = document.querySelector('.chat-viewer');
    if (!viewer) {
        return;
    }

    const bar = viewer.querySelector('.chat-reading-bar');
    const activity = viewer.querySelector('#chat-activity');
    const activityToggle = viewer.querySelector('[data-chat-activity-toggle]');
    const status = viewer.querySelector('[data-chat-status]');
    const dateLabel = viewer.querySelector('.chat-browsing-date time');
    const backToReply = viewer.querySelector('[data-chat-back-reply]');
    const backToTop = viewer.querySelector('#sticky_btn_up');
    const dates = new Map([...viewer.querySelectorAll('.chat-date')].map(heading => [heading.firstElementChild.dateTime, heading]));
    const messages = new Map([...viewer.querySelectorAll('[data-chat-message-id]')].map(message => [message.dataset.chatMessageId, message]));
    let replyOrigin;
    let activityReady = false;
    let scrollQueued = false;
    let highlight;

    function setDate(date) {
        if (dateLabel && dateLabel.dataset.browsingDate !== date) {
            dateLabel.dateTime = date;
            dateLabel.dataset.browsingDate = date;
            dateLabel.textContent = dates.get(date).dataset.chatShortDate;
        }
    }

    function updateBrowsingDate() {
        scrollQueued = false;
        sticky_btn_up_scroll(backToTop);
        const edge = bar.getBoundingClientRect().bottom + 24;
        let activeDate;
        for (const [date, heading] of dates) {
            if (activeDate && heading.getBoundingClientRect().top > edge) {
                break;
            }
            activeDate = date;
        }
        if (activeDate) {
            setDate(activeDate);
        }
    }

    function jumpToDate(date) {
        const heading = dates.get(date);
        if (!heading) {
            return;
        }
        heading.focus({preventScroll: true});
        heading.scrollIntoView({block: 'start'});
        setDate(date);
        if (status) {
            status.textContent = `Browsing ${dateLabel.textContent}.`;
        }
    }

    function jumpToMessage(message) {
        if (highlight) {
            highlight.classList.remove('chat-jump-target');
        }
        highlight = message;
        message.classList.add('chat-jump-target');
        message.focus({preventScroll: true});
        message.scrollIntoView({block: 'start'});
        if (status) {
            status.textContent = 'Jumped to the linked message.';
        }
    }

    function loadActivity() {
        if (!activityReady) {
            window.setupChatActivity(activity, dates, jumpToDate);
            activityReady = true;
        }
    }

    if (activityToggle) {
        activityToggle.addEventListener('click', () => {
            const open = activity.hidden || activity.getBoundingClientRect().top < bar.getBoundingClientRect().bottom;
            activity.hidden = !open;
            activityToggle.setAttribute('aria-expanded', String(open));
            if (open) {
                loadActivity();
                activity.scrollIntoView({block: 'start'});
            }
        });
        if (!activity.hidden) {
            loadActivity();
        }
    }

    new ResizeObserver(() => {
        viewer.style.setProperty('--chat-controls-height', `${bar.offsetHeight}px`);
        updateBrowsingDate();
    }).observe(bar);
    window.addEventListener('scroll', () => {
        if (!scrollQueued) {
            scrollQueued = true;
            requestAnimationFrame(updateBrowsingDate);
        }
    }, {passive: true});
    updateBrowsingDate();
    backToTop.addEventListener('click', goToTop);
    const currentMessage = messages.get(viewer.dataset.chatRequestedMessage);
    if (currentMessage && !window.location.hash) {
        window.addEventListener('load', () => jumpToMessage(currentMessage), {once: true});
    }

    const slider = viewer.querySelector('#chat-image-visibility');
    function updateImages(value) {
        slider.value = value;
        viewer.style.setProperty('--object-image-blur', `${15 - value}px`);
        viewer.classList.toggle('chat-hide-images', value === 0);
        slider.setAttribute('aria-valuetext', value === 0 ? 'Hidden' : value === 15 ? 'Revealed' : `${(15 - value).toFixed(1)} pixel blur`);
        viewer.querySelectorAll('[data-chat-image-level]').forEach(button => {
            button.setAttribute('aria-pressed', String(Number(button.dataset.chatImageLevel) === value));
        });
    }
    if (slider) {
        slider.addEventListener('input', () => updateImages(Number(slider.value)));
        updateImages(Number(slider.value));
    }

    let languageChart;
    function showLanguages(dialog) {
        const data = dialog.querySelector('#chat-language-data');
        if (!data || languageChart) {
            return;
        }
        const {stats, names} = JSON.parse(data.textContent);
        const element = dialog.querySelector('.chat-language-chart');
        const colors = ['#5470c6', '#91cc75', '#fac858', '#ee6666', '#73c0de', '#3ba272', '#fc8452', '#9a60b4', '#ea7ccc'];
        const links = [...dialog.querySelectorAll('.chat-language-list a')];
        const label = code => `${names[code] || code} (${code})`;
        links.forEach((link, index) => {
            link.firstElementChild.style.backgroundColor = colors[index % colors.length];
        });
        languageChart = echarts.init(element);
        languageChart.setOption({
            color: colors,
            tooltip: {
                trigger: 'item', renderMode: 'richText',
                formatter: ({name, value}) => `${label(name)}: ${value.toLocaleString()}`,
            },
            legend: {type: 'scroll', top: 5, left: 5, right: 5, formatter: label},
            series: [{
                type: 'pie', radius: ['40%', '70%'], center: ['50%', '55%'], data: stats,
                itemStyle: {borderRadius: 10, borderColor: '#fff', borderWidth: 2},
                label: {show: false, position: 'center'},
                labelLine: {show: false},
                emphasis: {label: {show: true, fontSize: 16, fontWeight: 'bold', formatter: ({name}) => label(name)}},
            }],
        });
        languageChart.on('click', 'series.pie', ({dataIndex}) => {
            links[dataIndex]?.click();
        });
        new ResizeObserver(() => {
            if (element.clientWidth) {
                languageChart.resize();
            }
        }).observe(element);
    }

    const imageDialog = viewer.querySelector('dialog#chat-image-viewer');
    let gallery = [];
    let imageIndex = 0;

    function selectImage(index) {
        imageIndex = Math.min(gallery.length - 1, Math.max(0, index));
        const attachment = gallery[imageIndex];
        const source = attachment.querySelector('img');
        const image = imageDialog.querySelector('img');
        const scroll = image.parentElement;
        const reveal = imageDialog.querySelector('[data-chat-reveal]');
        image.src = source.currentSrc || source.src;
        image.alt = source.alt;
        imageDialog.querySelector('h2').textContent = source.alt;
        imageDialog.querySelector('.chat-image-viewer-details').replaceChildren(attachment.querySelector('.chat-image-evidence').cloneNode(true));
        scroll.scrollTop = 0;
        scroll.classList.remove('chat-reveal-image');
        reveal.setAttribute('aria-pressed', 'false');
        reveal.textContent = 'Reveal this image';
        imageDialog.querySelector('[data-chat-image-step="-1"]').disabled = imageIndex === 0;
        imageDialog.querySelector('[data-chat-image-step="1"]').disabled = imageIndex === gallery.length - 1;
    }

    async function translateMessage(button) {
        const message = button.closest('.chat-message');
        const section = message.querySelector('[data-chat-translation]');
        const content = section.querySelector('.post-translation-text');
        const feedback = message.querySelector('[data-chat-message-status]');
        button.disabled = true;
        feedback.hidden = false;
        feedback.textContent = 'Translating…';
        try {
            const response = await fetch(viewer.dataset.chatMessageTranslation, {
                method: 'POST',
                body: new URLSearchParams({id: message.dataset.chatMessageId}),
            });
            if (!response.ok) {
                throw new Error('Translation failed.');
            }
            const data = await response.json();
            if (data.translation) {
                content.textContent = data.translation;
                section.hidden = false;
                feedback.hidden = true;
            } else {
                feedback.textContent = 'No translation available.';
            }
        } catch {
            feedback.textContent = 'Could not translate this message.';
        } finally {
            button.disabled = false;
        }
    }

    viewer.classList.add('chat-enhanced');
    const textObserver = new ResizeObserver(entries => {
        for (const {target} of entries) {
            const container = target.parentElement;
            const button = container.querySelector('.chat-expand-text');
            const expanded = button.getAttribute('aria-expanded') === 'true';
            button.hidden = !expanded && target.scrollHeight <= target.clientHeight + 1;
            container.classList.toggle('chat-has-overflow', !button.hidden && !expanded);
        }
    });
    for (const text of viewer.querySelectorAll('.chat-message-text')) {
        textObserver.observe(text);
    }

    function setTextExpanded(button, expanded) {
        button.setAttribute('aria-expanded', String(expanded));
        button.textContent = expanded ? 'Show less' : 'Show full message';
        button.parentElement.classList.toggle('chat-text-expanded', expanded);
        if (expanded) {
            button.hidden = false;
            button.parentElement.classList.remove('chat-has-overflow');
        }
    }

    if (viewer.querySelector('.chat-extractions')) {
        function revealExtractedMatch() {
            const id = window.location.hash.slice(1);
            if (!id) {
                return;
            }
            const match = viewer.querySelector(`.chat-extracted-mark#${CSS.escape(id)}`);
            if (match) {
                const content = match.closest('.chat-message-text');
                if (match.offsetTop + match.offsetHeight > content.clientHeight) {
                    setTextExpanded(content.parentElement.querySelector('.chat-expand-text'), true);
                }
                match.focus({preventScroll: true});
                match.scrollIntoView({block: 'start'});
            }
        }
        window.addEventListener('hashchange', revealExtractedMatch);
        revealExtractedMatch();
    }

    viewer.addEventListener('change', event => {
        if (event.target.matches('[data-chat-reset-translation]')) {
            event.target.form.elements.translation.value = '';
        }
    });

    viewer.addEventListener('click', event => {
        const dialogButton = event.target.closest('[data-chat-dialog]');
        if (dialogButton) {
            const dialog = viewer.querySelector(`dialog#${CSS.escape(dialogButton.dataset.chatDialog)}`);
            dialog.showModal();
            if (dialog.id === 'chat-languages') {
                showLanguages(dialog);
            }
            return;
        }
        const dateLink = event.target.closest('[data-chat-date-link]');
        if (dateLink) {
            event.preventDefault();
            dateLink.closest('dialog').close();
            jumpToDate(dateLink.firstElementChild.dateTime);
            return;
        }
        const replyLink = event.target.closest('[data-chat-reply]');
        if (replyLink && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) {
            const target = messages.get(replyLink.dataset.chatReply);
            if (target) {
                event.preventDefault();
                replyOrigin = replyLink.closest('article');
                backToReply.hidden = false;
                jumpToMessage(target);
            } else {
                sessionStorage.setItem('ail-chat-reply-origin', JSON.stringify({target: replyLink.href, origin: window.location.href, message: replyLink.closest('article').dataset.chatMessageId}));
            }
            return;
        }
        if (event.target.closest('[data-chat-back-reply]')) {
            backToReply.hidden = true;
            if (replyOrigin instanceof HTMLElement) {
                jumpToMessage(replyOrigin);
            } else if (replyOrigin) {
                const origin = new URL(replyOrigin.origin);
                const source = origin.searchParams.get('subtype');
                const target = origin.searchParams.get('id');
                if (origin.origin === window.location.origin && source && target) {
                    origin.searchParams.set('message', replyOrigin.message);
                    origin.hash = '';
                    window.location.assign(origin);
                }
            }
            return;
        }
        const blur = event.target.closest('[data-chat-image-level]');
        if (blur) {
            updateImages(Number(blur.dataset.chatImageLevel));
            return;
        }
        const enlarge = event.target.closest('[data-chat-enlarge]');
        if (enlarge) {
            gallery = [...enlarge.closest('.post-images').querySelectorAll('[data-chat-attachment]')];
            selectImage(gallery.indexOf(enlarge.closest('[data-chat-attachment]')));
            imageDialog.showModal();
            return;
        }
        const step = event.target.closest('[data-chat-image-step]');
        if (step) {
            selectImage(imageIndex + Number(step.dataset.chatImageStep));
            return;
        }
        const reveal = event.target.closest('[data-chat-reveal]');
        if (reveal) {
            const visible = imageDialog.querySelector('.chat-full-image').classList.toggle('chat-reveal-image');
            reveal.setAttribute('aria-pressed', String(visible));
            reveal.textContent = visible ? 'Use image blur' : 'Reveal this image';
            return;
        }
        const languageEditor = event.target.closest('[data-chat-language-editor]');
        if (languageEditor) {
            const editor = languageEditor.closest('.chat-message').querySelector('.language-editor');
            editor.hidden = !editor.hidden;
            languageEditor.setAttribute('aria-expanded', String(!editor.hidden));
            if (!editor.hidden) {
                const control = editor.querySelector('select');
                if (control.options.length === 1) {
                    const selected = control.value;
                    const options = viewer.querySelector('#chat-language-options').content.cloneNode(true);
                    if (selected) {
                        control.replaceChildren(options);
                    } else {
                        control.append(options);
                    }
                    control.value = selected;
                }
                control.focus();
            }
            return;
        }
        const translate = event.target.closest('[data-chat-translate-message]');
        if (translate) {
            translateMessage(translate);
            return;
        }
        const hideTranslation = event.target.closest('[data-chat-hide-translation]');
        if (hideTranslation) {
            hideTranslation.closest('[data-chat-translation]').hidden = true;
            return;
        }
        const expand = event.target.closest('.chat-expand-text');
        if (expand) {
            const expanded = expand.getAttribute('aria-expanded') !== 'true';
            const container = expand.parentElement;
            setTextExpanded(expand, expanded);
            if (!expanded && expand.getBoundingClientRect().top < bar.getBoundingClientRect().bottom) {
                container.scrollIntoView({block: 'start'});
            }
        }
    });

    if (currentMessage && backToReply) {
        const saved = sessionStorage.getItem('ail-chat-reply-origin');
        if (saved) {
            sessionStorage.removeItem('ail-chat-reply-origin');
            const origin = JSON.parse(saved);
            if (origin.target === window.location.href) {
                replyOrigin = origin;
                backToReply.hidden = false;
            }
        }
    }

    const channelTable = viewer.querySelector('[data-chat-channels]');
    if (channelTable) {
        const label = channelTable.dataset.chatChannels;
        const table = $(channelTable).DataTable({
            autoWidth: false,
            dom: 't<"chat-channel-pagination"ip>',
            pageLength: 10,
            order: [[4, 'desc']],
            columnDefs: [{targets: [1, 2, 3, 4, 5], visible: false}],
            language: {
                info: '_START_–_END_ of _TOTAL_ ' + label,
                infoEmpty: '0 ' + label,
                infoFiltered: '(filtered from _MAX_)',
                zeroRecords: 'No matching ' + label + '.',
            },
        });
        const controls = channelTable.closest('.chat-channel-directory').querySelector('[data-chat-channel-controls]');
        controls.querySelector('[data-chat-channel-search]').addEventListener('input', event => {
            table.search(event.target.value).draw();
        });
        controls.querySelector('[data-chat-channel-sort]').addEventListener('change', event => {
            const [column, direction] = event.target.value.split(':');
            table.order([[Number(column), direction]]).draw();
        });
        controls.querySelector('[data-chat-channel-page-size]').addEventListener('change', event => {
            table.page.len(Number(event.target.value)).draw();
        });
        controls.hidden = false;
    }
    document.getElementById('page-Chats-Explorer')?.classList.add('active');
})();
