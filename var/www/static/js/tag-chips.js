window.AILTagChips = (() => {
    'use strict';

    const palettes = JSON.parse(document.getElementById('ail-tag-palette').textContent);
    const encoder = new TextEncoder();

    // Match the UTF-8 byte hash in MISP TagChipTool and the server renderer.
    function namespaceHue(namespace) {
        let hash = 2166136261;
        const lower = namespace.replace(/[A-Z]/g, letter => letter.toLowerCase());
        for (const byte of encoder.encode(lower)) {
            hash = Math.imul(hash ^ byte, 16777619) >>> 0;
        }
        return hash % 360;
    }

    function describe(tag) {
        const raw = tag.replace(/^[ \t\n\r\x00\x0b]+|[ \t\n\r\x00\x0b]+$/g, '');
        const equals = raw.indexOf('=');
        const head = equals === -1 ? raw : raw.slice(0, equals);
        const colon = head.indexOf(':');
        let namespace = colon > 0 ? head.slice(0, colon) : '';
        let path = namespace ? head.slice(colon + 1).split(':') : [];
        const value = equals === -1 ? (path.length ? path.pop() : head) : raw.slice(equals + 1).replace(/^"+|"+$/g, '');
        const key = namespace.toLowerCase();
        const galaxyType = key === 'misp-galaxy' && equals !== -1 ? path[0].toLowerCase() : '';
        const groupKey = galaxyType ? 'galaxy:' + galaxyType : key && 'taxonomy:' + key;
        let groupLabel = galaxyType || namespace;
        let groupHue = groupKey ? namespaceHue(groupLabel) : 0;
        let hue = 0;
        let saturation = 0;
        let colour;
        let iconClass;

        if (galaxyType && Object.hasOwn(palettes.galaxies, galaxyType)) {
            [namespace, hue, iconClass] = palettes.galaxies[galaxyType];
            groupLabel = namespace;
            groupHue = hue;
            saturation = 62;
            path = [];
        } else if (Object.hasOwn(palettes.taxonomies, key)) {
            [hue, saturation, colour] = palettes.taxonomies[key][raw.toLowerCase()] || [200, 62, '#0088cc'];
        } else if (namespace) {
            hue = namespaceHue(namespace);
            saturation = 62;
        }

        return {namespace, path, value: value || raw, hue, saturation, colour, iconClass, groupKey, groupLabel, groupHue};
    }

    function galaxyIcon(iconClass) {
        const icon = document.createElement('i');
        icon.className = 'ail-tag-galaxy-icon ' + iconClass;
        icon.setAttribute('aria-hidden', 'true');
        return icon;
    }

    function render(tag) {
        const {namespace, path, value, hue, saturation, colour, iconClass, groupKey} = describe(tag);
        const chip = document.createElement('span');
        chip.className = 'ail-tag-chip';
        chip.classList.toggle('ail-tag-chip-infoleak', groupKey === 'taxonomy:infoleak');
        chip.title = tag;
        chip.setAttribute('aria-label', tag);
        chip.style.setProperty('--ail-tag-hue', hue);
        chip.style.setProperty('--ail-tag-saturation', `${saturation}%`);
        if (colour) {
            chip.classList.add('ail-tag-chip-declared');
            chip.classList.toggle('ail-tag-chip-neutral', saturation === 0);
            chip.style.setProperty('--ail-tag-colour', colour);
        }

        if (namespace) {
            const ancestry = document.createElement('span');
            ancestry.className = 'ail-tag-path';
            ancestry.classList.toggle('ail-tag-path-namespace-only', !path.length);
            if (iconClass) {
                ancestry.append(galaxyIcon(iconClass));
            }
            const label = document.createElement('b');
            label.textContent = namespace;
            ancestry.append(label);
            for (const segment of path) {
                const separator = document.createElement('span');
                separator.textContent = ' › ';
                separator.setAttribute('aria-hidden', 'true');
                ancestry.append(separator, segment);
            }
            chip.append(ancestry);
        } else {
            chip.classList.add('ail-tag-chip-single');
        }

        const leaf = document.createElement('span');
        leaf.className = 'ail-tag-value';
        leaf.textContent = value;
        chip.append(leaf);
        return chip;
    }

    function tagOptions(data) {
        return data.map(tag => typeof tag === 'string' ? {id: tag, name: tag} : tag);
    }

    function groupedChips(items) {
        const groups = [];
        const byKey = new Map();
        for (const {tag, element} of items) {
            const chip = describe(tag);
            let group = byKey.get(chip.groupKey);
            if (!group) {
                group = {chip, elements: []};
                groups.push(group);
                if (chip.groupKey) {
                    byKey.set(chip.groupKey, group);
                }
            }
            group.elements.push(element);
        }
        return groups.map(({chip, elements}) => {
            if (elements.length === 1) {
                return elements[0];
            }
            const group = document.createElement('span');
            group.className = 'ail-tag-group';
            group.setAttribute('role', 'group');
            group.setAttribute('aria-label', chip.groupLabel);
            group.style.setProperty('--ail-tag-group-hue', chip.groupHue);
            const heading = document.createElement('span');
            heading.className = 'ail-tag-group-heading';
            if (chip.iconClass) {
                heading.append(galaxyIcon(chip.iconClass));
            }
            const label = document.createElement('b');
            label.textContent = chip.groupLabel;
            heading.append(label);
            const members = document.createElement('span');
            members.className = 'ail-tag-group-members';
            members.append(...elements);
            group.append(heading, members);
            return group;
        });
    }

    function renderList(tags, {compact = false, inline = false} = {}) {
        const items = (Array.isArray(tags) ? tags : [tags])
            .filter(tag => typeof tag === 'string' && tag);
        const inlineLayout = compact || inline;
        if (inlineLayout && !items.length) {
            return null;
        }
        const list = document.createElement(inlineLayout ? 'span' : 'div');
        if (inlineLayout) {
            list.className = 'ail-tag-collection-inline';
            list.classList.toggle('ail-tag-collection-compact', compact);
            list.append(...items.map(render));
        } else {
            list.append(...groupedChips(items.map(tag => ({tag, element: render(tag)}))));
        }
        return list;
    }

    function renderTooltip(tags) {
        const list = renderList(tags, {inline: true});
        list?.classList.add('ail-tag-collection-tooltip');
        return list;
    }

    function tableFilterText(value) {
        // DataTables decodes entities in filter values through innerHTML.
        return typeof value === 'string' ? value.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;') : value;
    }

    function picker(element, options) {
        const settings = Object.assign({
            cls: 'ail-tag-picker',
            selectionCls: 'ail-tag-picked',
            selectionPosition: 'bottom',
            expandOnFocus: false,
            openOnClick: true,
            triggerLabel: 'Toggle tag suggestions',
            sortOrder: 'name',
            useZebraStyle: false,
            emptyText: 'Search tags…',
            groupBy(option) {
                const {groupKey, groupLabel} = describe(option.id);
                return {key: groupKey, label: groupLabel || 'Custom tags'};
            },
            renderer(option) {
                const chip = render(option.id);
                if (option.name === option.id) {
                    return chip;
                }
                const item = document.createElement('div');
                const matches = document.createElement('small');
                matches.className = 'ail-tag-matches';
                matches.textContent = option.name.startsWith(option.id)
                    ? option.name.slice(option.id.length).replace(/^\s*-?\s*/, '') : option.name;
                item.append(chip, matches);
                return item;
            },
            selectionRenderer: option => render(option.id),
            selectionLayout(items, selection) {
                return groupedChips(items.map((item, index) => ({tag: selection[index].id, element: item[0]})));
            },
        }, options);
        settings.data = tagOptions(settings.data);
        settings.inputCfg = Object.assign({'aria-label': settings.emptyText}, settings.inputCfg);
        return window.jQuery(element).tagSuggest(settings);
    }

    function scopedPicker(id, name, value = []) {
        const input = document.getElementById(id);
        const field = input.closest('[data-tag-field]');
        const scope = field.querySelector('[data-tag-scope]');
        const status = field.querySelector('[data-tag-status]');
        const retry = field.querySelector('[data-tag-retry]');
        // Seed stored selections before loading the enabled choices. A saved
        // tag may have been disabled since the selection was first made.
        input.disabled = false;
        input.removeAttribute('id');
        const control = picker(input, {
            id: id + '-picker',
            data: value,
            value,
            name,
            width: field.clientWidth,
            emptyText: input.placeholder,
            inputCfg: {id},
        });
        let pending;

        function load() {
            if (pending) {
                pending.abort();
            }
            status.textContent = 'Loading tags…';
            retry.hidden = true;
            control.setData([]);
            pending = window.jQuery.getJSON(scope.value).done(data => {
                control.setData(tagOptions(data));
                status.textContent = data.length ? '' : 'No enabled tags in this scope.';
            }).fail((_request, reason) => {
                if (reason !== 'abort') {
                    status.textContent = 'Could not load tags.';
                    retry.hidden = false;
                }
            });
        }

        scope.addEventListener('change', load);
        retry.addEventListener('click', load);
        load();
        return control;
    }

    return {render, renderList, renderTooltip, tableFilterText, picker, scopedPicker};
})();
