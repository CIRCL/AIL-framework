/* Shared Pivotick rendering and previews for correlation and relationship pages. */
(function () {
    'use strict';
    const config = JSON.parse(document.getElementById('correlation-config').textContent);
    const relationshipView = config.kind === 'relationship';
    const all_graph = window.all_graph = {};
    const PivotickGraph = window.Pivotick;
    const PivotickNode = PivotickGraph.Node;
    const PivotickEdge = PivotickGraph.Edge;
    let hoveredNode = null;
    const hoverElements = new Set();
    const iconColors = new Map();

    function icon_color(background) {
        if (iconColors.has(background)) {
            return iconColors.get(background);
        }
        // Compare WCAG contrast against the actual fill, including named colors.
        const {r, g, b} = d3.rgb(background);
        const [red, green, blue] = [r, g, b].map(component => {
            const channel = component / 255;
            return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
        });
        const luminance = 0.2126 * red + 0.7152 * green + 0.0722 * blue;
        const blackContrast = (luminance + 0.05) / 0.05;
        const whiteContrast = 1.05 / (luminance + 0.05);
        const foreground = whiteContrast > blackContrast ? '#ffffff' : '#000000';
        iconColors.set(background, foreground);
        return foreground;
    }

    function style_page_icons() {
        // These include filter types with no nodes in the current graph.
        for (const icon of document.querySelectorAll('.correlation-workspace .correlation-legend-icon')) {
            icon.style.color = icon_color(icon.style.backgroundColor);
        }
        const details = document.getElementById('correlation-object-details');
        const background = details.style.getPropertyValue('--correlation-object-color');
        details.style.setProperty('--correlation-icon-color', icon_color(background));
    }

    function render_start_ring(node) {
        if (node.id !== config.object.gid) {
            return;
        }
        // Draw behind Pivotick's normal node so selection can use its own stroke.
        const group = node.getGraphElement();
        if (!group) {
            return;
        }
        const ring = document.createElementNS(group.namespaceURI, 'circle');
        ring.setAttribute('class', 'correlation-start-ring');
        ring.setAttribute('r', node.getStyle().size);
        group.appendChild(ring);
    }

    function clear_hover() {
        for (const element of hoverElements) {
            element.classList.remove('correlation-connected');
        }
        hoverElements.clear();
        hoveredNode = null;
    }

    function hover_node(event, node) {
        clear_hover();
        hoveredNode = node;
        if (relationshipView) {
            return;
        }
        // Drawn edges already account for hidden objects and packed groups.
        for (const edge of all_graph.node_graph.getDrawnEdgesTouching([node])) {
            const neighbour = edge.from === node ? edge.to : edge.from;
            for (const part of [edge, neighbour]) {
                const element = part.getGraphElement();
                if (element) {
                    hoverElements.add(element);
                }
            }
        }
        for (const element of hoverElements) {
            element.classList.add('correlation-connected');
        }
    }

    function build_tooltip_html(title, data) {
        const excludedKeys = ['tags', 'id', 'img', 'svg_icon', 'icon', 'link', 'type', 'tags_safe', 'is_tags_safe'];
        const prettifyKey = function(key) {
            return sanitize_text((key || '').replace(/_/g, ' '));
        };
        const formatDate = function(value) {
            if (typeof value === 'string' && value.length === 8 && /^\d+$/.test(value)) {
                return value.slice(0, 4) + '-' + value.slice(4, 6) + '-' + value.slice(6, 8);
            }
            return sanitize_text(value);
        };
        const buildDetailRow = function(label, value) {
            if (value === null || value === undefined || value === '') {
                return '';
            }
            return '<div class="pivotik-tooltip-row"><span class="pivotik-tooltip-label">' + prettifyKey(label) +
                '</span><span class="pivotik-tooltip-value">' + sanitize_text(value) + '</span></div>';
        };

        let desc = '<div class="card pivotik-tooltip-card">';
        desc = desc + '<div class="card-body p-2">';
        desc = desc + '<div class="pivotik-tooltip-details">';

        if (Object.prototype.hasOwnProperty.call(data, 'status')) {
            const statusLabel = data.status ? 'UP' : 'DOWN';
            const statusClass = data.status ? 'success' : 'danger';
            const statusIcon = data.status ? 'fa-check-circle' : 'fa-times-circle';
            desc = desc + '<div class="pivotik-tooltip-row"><span class="pivotik-tooltip-label">Status</span><span class="pivotik-tooltip-value"><span class="badge badge-' + statusClass + '"><i class="fas ' + statusIcon + ' mr-1"></i>' + statusLabel + '</span></span></div>';
        }

        Object.keys(data).forEach(function(key) {
            if (excludedKeys.includes(key) || key === 'status' || !data[key]) {
                return;
            }
            if (key === 'first_seen' || key === 'last_seen') {
                desc = desc + buildDetailRow(key, formatDate(data[key]));
            } else {
                desc = desc + buildDetailRow(key, data[key]);
            }
        });

        desc = desc + '</div>';

        const tags = AILTagChips.renderTooltip(data.tags);
        if (tags) {
            tags.classList.add('pivotik-tooltip-tags');
            desc += tags.outerHTML;
        }

        if (data.img) {
            desc = desc + '<div class="pivotik-tooltip-image">';
            if (data.tags_safe) {
                const endpoint = data.type === 'screenshot' ? config.urls.screenshot : data.type === 'favicon' ? config.urls.favicon : config.urls.image;
                desc = desc + '<img src="' + sanitize_text(endpoint + data.img) + '" class="img-thumbnail correlation-tooltip-image object_image" style="max-height: 14rem;"/>';
            } else {
                desc = desc + '<span class="my-2 fa-stack fa-4x"><i class="fas fa-stack-1x fa-image"></i><i class="fas fa-stack-2x fa-ban" style="color:Red"></i></span>';
            }
            desc = desc + '</div>';
        }

        desc = desc + '</div></div>';
        return desc;
    }

    function render_pivotick_tooltip(element) {
        const wrapper = document.createElement('div');
        const elementData = typeof element.getData === 'function' ? (element.getData() || {}) : {};
        if (elementData._misp && all_graph.misp_expansion) {
            return all_graph.misp_expansion.renderDetails(element);
        }
        const isNode = (typeof element.degree === 'function') || !!elementData._ail;
        if (!isNode) {
            const label = sanitize_text((elementData && elementData.label) ? elementData.label : 'Relationship');
            wrapper.innerHTML = '<div class="px-2 py-1"><b>' + label + '</b></div>';
            return wrapper;
        }

        const nodeId = get_node_id(element);
        const title = get_node_text(element);
        if (!nodeId) {
            wrapper.innerHTML = '<div class="px-2 py-1"><b>' + sanitize_text(title || 'Object') + '</b></div>';
            return wrapper;
        }
        const ail = elementData._ail || elementData;

        if (ail.tooltip_html) {
            wrapper.innerHTML = ail.tooltip_html;
            append_misp_annotations(wrapper, element);
            return wrapper;
        }

        wrapper.innerHTML = '<div class="card pivotik-tooltip-card"><div class="card-body p-2"><div class="d-flex align-items-center"><div class="spinner-border spinner-border-sm text-warning mr-2" role="status"></div><span>Loading details...</span></div></div></div>';

        $.getJSON(config.urls.description, {object_id: nodeId},
            function(data) {
                const html = build_tooltip_html(title, data);
                ail.tooltip_html = html;
                wrapper.innerHTML = html;
                append_misp_annotations(wrapper, element);
            }
        ).fail(function(error) {
            wrapper.innerHTML = '<div class="card pivotik-tooltip-card"><div class="card-body p-2"><div class="text-danger"><i class="fas fa-times-circle mr-1"></i>' + sanitize_text(error.statusText || 'Error while loading tooltip') + '</div></div></div>';
        });

        return wrapper;
    }


    function append_misp_annotations(wrapper, element) {
        if (all_graph.misp_expansion?.properties(element).length) {
            wrapper.append(all_graph.misp_expansion.renderDetails(element));
        }
    }


    function get_icon_unicode_value(nodeStyle) {
        return (nodeStyle && (nodeStyle.icon_text || nodeStyle.icon)) || '';
    }

    function get_icon_codepoint(iconValue) {
        if (!iconValue) {
            return null;
        }
        const cp = iconValue.codePointAt(0);
        if (!cp) {
            return null;
        }
        return cp.toString(16).toUpperCase();
    }

    function is_svg_icon(nodeStyle) {
        return nodeStyle && nodeStyle.style === 'svg' && nodeStyle.icon;
    }

    function build_icon_class(nodeStyle) {
        if (is_svg_icon(nodeStyle)) {
            return '';
        }
        const baseClass = (nodeStyle && (nodeStyle.icon_class || nodeStyle.style)) || '';
        const iconValue = get_icon_unicode_value(nodeStyle);
        const codepoint = get_icon_codepoint(iconValue);
        if (!codepoint) {
            return baseClass;
        }
        return (baseClass + ' pvt-ail-icon-' + codepoint).trim();
    }

    function build_svg_icon(nodeStyle) {
        if (is_svg_icon(nodeStyle)) {
            return nodeStyle.icon;
        }
        return undefined;
    }

    function inject_icon_css_rules(nodes) {
        const styleId = 'pivotick-ail-icon-map';
        let styleTag = document.getElementById(styleId);
        if (!styleTag) {
            styleTag = document.createElement('style');
            styleTag.id = styleId;
            document.head.appendChild(styleTag);
        }
        const rules = [];
        nodes.forEach(function(node) {
            if (is_svg_icon(node.style)) {
                return;
            }
            const iconValue = get_icon_unicode_value(node.style);
            const codepoint = get_icon_codepoint(iconValue);
            if (codepoint) {
                rules.push('.pvt-ail-icon-' + codepoint + '::before { content: ' + JSON.stringify(String.fromCodePoint(parseInt(codepoint, 16))) + '; }');
            }
        });
        styleTag.textContent = rules.join('\n');
    }

    const SIDEBAR_HIDDEN_KEYS = new Set([
        'icon',
        'shape',
        'style',
        'text',
        'url',
        'x',
        'y',
        'vx',
        'vy',
        'fx',
        'fy',
        '_ail',
    ]);

    function build_sidebar_properties(element) {
        const data = (element && typeof element.getData === 'function') ? (element.getData() || {}) : (element || {});
        if (data._misp && all_graph.misp_expansion) {
            return all_graph.misp_expansion.properties(element);
        }
        return Object.entries(data)
            .filter(function(entry) {
                const key = entry[0];
                const value = entry[1];
                return key && value !== null && value !== undefined && value !== '' && !SIDEBAR_HIDDEN_KEYS.has(key);
            })
            .map(function(entry) {
                const [name, value] = entry;
                return {name, value: name === 'tags' && Array.isArray(value) ? AILTagChips.renderList(value) : value};
            }).concat(all_graph.misp_expansion?.properties(element) || []);
    }

    function build_group_style(group) {
        const types = Object.keys(group.typeCounts);
        if (types.length !== 1 || !types[0]) {
            return;
        }
        const style = group.members[0]?.getStyle() || {};
        if (!style.iconClass && !style.iconUnicode && !style.svgIcon) {
            return;
        }
        return {
            badges: [{
                position: 'ne',
                color: 'var(--pvt-menu-bg-color)',
                iconClass: style.iconClass,
                iconUnicode: style.iconUnicode,
                svgIcon: style.svgIcon,
                title: types[0] + ' objects',
            }],
        };
    }

    function group_shared_relationships(view) {
        const groups = new Map();
        for (const node of view.nodes) {
            if (!node.getData()._ail || node.id === config.object.gid) {
                continue;
            }
            const neighbours = new Set([...view.inNeighbours(node), ...view.outNeighbours(node)].map(neighbour => neighbour.id));
            if (!neighbours.size || neighbours.has(node.id)) {
                continue;
            }
            const relations = new Set();
            for (const [direction, edges] of [['in', node.getEdgesIn()], ['out', node.getEdgesOut()]]) {
                for (const edge of edges) {
                    const other = direction === 'in' ? edge.from : edge.to;
                    if (edge.visible && neighbours.has(other.id)) {
                        relations.add(JSON.stringify([direction, edge.getData().label || '', other.id]));
                    }
                }
            }
            if (relations.size) {
                groups.set(node.id, JSON.stringify([node.id.split(':', 1)[0], [...relations].sort()]));
            }
        }
        return groups;
    }

    function group_shared_correlations(view) {
        const groups = new Map();
        const rootId = config.object.gid;
        for (const node of view.nodes) {
            const ail = node.getData()._ail;
            if (!ail || node.id === rootId) {
                continue;
            }
            const neighbours = new Set([...view.inNeighbours(node), ...view.outNeighbours(node)].map(neighbour => neighbour.id));
            if (neighbours.size === 0 || neighbours.has(node.id)) {
                continue;
            }
            const type = node.id.split(':', 1)[0];
            groups.set(node.id, JSON.stringify([[...neighbours].sort(), type]));
        }
        return groups;
    }


    function create_graph(data, view) {
        const graphContainer = document.getElementById('graph');

        inject_icon_css_rules(data.nodes);

        const nodeById = {};
        const nodes = data.nodes.map(function(n) {
            // The shared response overrides node_color with orange for the starting object.
            const useTypeColor = !relationshipView && n.id === config.object.gid;
            const color = useTypeColor ? n.style.color : n.style.node_color || n.style.color;
            const iconColor = relationshipView ? '#000000' : icon_color(color);
            const svgIcon = build_svg_icon(n.style);
            nodeById[n.id] = new PivotickNode(n.id, {
                ...n,
                label: n.text,
                _ail: n,
            }, {
                color,
                size: n.style.node_radius || n.style.radius || 5,
                iconClass: build_icon_class(n.style),
                svgIcon,
                iconColor,
                // Pivotick passes strokeColor to SVG currentColor and textColor to font icons.
                ...(!relationshipView && svgIcon ? {strokeColor: iconColor} : {}),
                text: '',
                textColor: iconColor,
            });
            return nodeById[n.id];
        });

        const edges = data.links.map(function(l, i) {
            const sourceId = typeof l.source === 'object' ? l.source.id : l.source;
            const targetId = typeof l.target === 'object' ? l.target.id : l.target;
            return new PivotickEdge(
                'e' + i,
                nodeById[sourceId],
                nodeById[targetId],
                { label: l.relationship || '' },
                {},
                relationshipView
            );
        }).filter(edge => edge.from && edge.to);

        clear_hover();
        all_graph.misp_expansion?.destroy();
        all_graph.legend?.destroy();
        all_graph.node_graph?.destroy();
        // Cancel viewport animations left by teardown before removing the old SVG.
        all_graph.node_graph?.renderer.getCanvasSelection().interrupt();
        graphContainer.replaceChildren();
        all_graph.node_graph = new PivotickGraph(graphContainer, { nodes: nodes, edges: edges }, {
            render: {
                type: 'svg',
                renderNode: relationshipView ? undefined : render_start_ring,
                enableNodeExpansion: false,
                groupStyle: build_group_style,
                defaultEdgeStyle: {
                    markerEnd: relationshipView ? 'arrow' : '',
                    markerStart: "",
                    curveStyle: 'straight',
                },
            },
            UI: {
                mode: 'full',
                theme: 'dark',
                legend: false,
                simplify: {
                    openConfirmAbove: Number.POSITIVE_INFINITY,
                    typeOf: function(node) {
                        const ail = node.getData()._ail;
                        return ail ? ail.id.split(':', 1)[0] : undefined;
                    },
                    rules: [
                        {
                            kind: 'custom',
                            id: relationshipView ? 'shared-relationships' : 'shared-correlations',
                            label: relationshipView ? 'Shared relationships' : 'Shared correlations',
                            description: relationshipView ? 'Objects of the same type with identical visible neighbours, relationship types and directions.' : 'Objects of the same type with the same set of neighbours in the displayed graph.',
                            minSize: 10,
                            partition: relationshipView ? group_shared_relationships : group_shared_correlations,
                        },
                        {kind: 'neighbours', enabled: false},
                        {kind: 'chains', enabled: false},
                        {kind: 'degree', enabled: false},
                        {kind: 'kcore', enabled: false},
                        {kind: 'communities', enabled: false},
                        {kind: 'landings', enabled: false},
                        {kind: 'manual', enabled: false},
                    ],
                },
                editors: {
                    nodeCreator: { enabled: false },
                    edgeCreator: { enabled: false },
                },
                tooltip: {
                    enabled: true,
                    render: render_pivotick_tooltip,
                },
                sidebar: {
                    collapsed: true,
                },
                table: {
                    columns: [
                        {key: 'name', label: 'Object', accessor: get_node_text, filterable: true},
                        {key: 'type', label: 'Type', type: 'select', accessor: node => node.getData()._ail ? node.id.split(':', 1)[0] : node.getData().type, filterable: true},
                        {key: 'correlations', label: relationshipView ? 'Loaded relationships' : 'Loaded correlations', type: 'numberRange', accessor: node => node.degree(), filterable: true},
                        {key: 'visibility', label: 'Visibility', accessor: node => !node.visible ? 'Hidden' : node.canvasRepresentative() !== node ? 'Packed' : 'Visible'},
                    ],
                    edgeColumns: [
                        {key: 'source', label: 'From', accessor: edge => get_node_text(edge.from), filterable: true},
                        {key: 'target', label: 'To', accessor: edge => get_node_text(edge.to), filterable: true},
                        ...(relationshipView ? [{key: 'relationship', label: 'Relationship', accessor: edge => edge.getData().label, filterable: true}] : []),
                    ],
                },
                propertiesPanel: {
                    nodePropertiesMap: build_sidebar_properties,
                    edgePropertiesMap: build_sidebar_properties,
                },

            },
            callbacks: {
                onNodeDbclick: doubleclick,
                onNodeHoverIn: hover_node,
                onNodeHoverOut: clear_hover,
                onCanvasClick: clear_hover,
            },
        });

        all_graph.legend = AILCorrelationGraphLegend.attach(all_graph.node_graph, document.getElementById('correlation-graph-legend'));
        all_graph.misp_expansion = AILMISPGraphPivots.attach(all_graph.node_graph, document.getElementById('misp-expansion-controls'));

        const graph = all_graph.node_graph;
        // A hidden or unpacked node can leave the canvas without a mouseleave event.
        graph.simplify.onChange(clear_hover);
        graph.queryEngine.on('filterChange', clear_hover);
        for (const rule of view?.rules || []) {
            graph.simplify.setRuleEnabled(rule.id, rule.enabled);
            graph.simplify.setRuleSetting(rule.id, rule.setting);
        }
        const open = new Set(view?.open || []);
        graph.simplify.getGroups().forEach(group => {
            if (open.has(all_graph.page.groupKey(group))) {
                graph.simplify.open(group.id);
            }
        });
        return graph;
    }

    function get_node_data(nodeLike) {
        if (!nodeLike) {
            return {};
        }
        if (typeof nodeLike.getData === 'function') {
            return nodeLike.getData() || {};
        }
        return nodeLike;
    }

    function get_node_id(nodeLike) {
        if (!nodeLike) {
            return null;
        }
        if (nodeLike.id) {
            return nodeLike.id;
        }
        const data = get_node_data(nodeLike);
        return data.id || (data._ail && data._ail.id) || null;
    }

    function get_node_text(nodeLike) {
        const data = get_node_data(nodeLike);
        const ail = data._ail || {};
        return ail.text || data.label || get_node_id(nodeLike) || '';
    }

    function doubleclick(event, node) {
        const data = get_node_data(node);
        if (data._misp) {
            return;
        }
        const ail = data._ail || data;
        if (ail.url) {
            window.open(ail.url, '_blank', 'noopener');
        }
    }

    function attach_relationship_charts() {
        document.querySelectorAll('[data-relationship-chart]').forEach(details => {
            let loading = false;
            let loaded = false;
            const name = details.dataset.relationshipChart;
            const status = details.querySelector('[data-chart-status]');
            const retry = details.querySelector('[data-chart-retry]');
            const load = async () => {
                if (loading || loaded || !details.open) {
                    return;
                }
                loading = true;
                status.textContent = 'Loading…';
                retry.hidden = true;
                const container = document.getElementById('relationship-' + name + '-chart');
                try {
                    const response = await fetch(config.urls[name], {credentials: 'same-origin', headers: {'Accept': 'application/json'}});
                    if (!response.ok || response.redirected) {
                        throw new Error('Unable to load this chart. Please try again.');
                    }
                    const data = await response.json();
                    if (!Array.isArray(data.data) || !data.meta) {
                        throw new Error('The server returned an invalid chart response.');
                    }
                    container.replaceChildren();
                    create_directed_chord_diagram('#' + container.id, data, 0, -1, mouseover_tooltip_ail_obj, mouseout_tooltip_ail_obj);
                    status.textContent = data.data.length ? 'All stored ' + name + ' for the starting chat. Graph filters do not change this chart.' : 'No ' + name + ' for this chat.';
                    loaded = true;
                } catch (error) {
                    container.replaceChildren();
                    status.textContent = error.message;
                    retry.hidden = false;
                } finally {
                    loading = false;
                }
            };
            details.addEventListener('toggle', load);
            retry.addEventListener('click', load);
        });
    }

    $(function() {
        if (!relationshipView) {
            style_page_icons();
        }
        attach_relationship_charts();
        all_graph.page = AILCorrelationPage.attach(config, create_graph);
        all_graph.page.load({settings: config.state, url: all_graph.page.appliedUrl, history: 'none'});
        const activity = document.getElementById('correlation-activity');
        if (activity && config.urls.activity) {
            activity.addEventListener('toggle', function() {
                if (activity.open && !activity.dataset.loaded && typeof window.create_line_chart === 'function') {
                    activity.dataset.loaded = 'true';
                    window.create_line_chart('graph_line', config.urls.activity);
                }
            });
        }
        document.addEventListener('keydown', function(event) {
            if (event.key.toLowerCase() !== 'h' || event.ctrlKey || event.metaKey || event.altKey || event.target.closest('input, textarea, select, [contenteditable]')) {
                return;
            }
            if (hoveredNode) {
                event.preventDefault();
                all_graph.page.hideObjects([hoveredNode]);
            }
        });
    });
})();
