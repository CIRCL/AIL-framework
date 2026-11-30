'use strict';

window.setupChatActivity = function (activity, dates, jumpToDate) {
    const weekdays = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
    const fullDate = new Intl.DateTimeFormat('en-GB', {dateStyle: 'full', timeZone: 'UTC'});
    const shortDate = new Intl.DateTimeFormat('en-GB', {dateStyle: 'medium', timeZone: 'UTC'});
    const monthLabel = new Intl.DateTimeFormat('en-GB', {month: 'short', timeZone: 'UTC'});
    const heatColors = ['#e6f1fa', '#c9dfed', '#a8c9dc', '#df9478', '#8c2945'];
    const heatChannels = heatColors.map(color => [1, 3, 5].map(offset => parseInt(color.slice(offset, offset + 2), 16)));
    const messageCount = count => `${count.toLocaleString()} ${count === 1 ? 'message' : 'messages'}`;
    const atUTC = date => new Date(`${date}T00:00:00Z`);

    async function fetchStats(url) {
        const response = await fetch(url, {headers: {Accept: 'application/json'}});
        if (!response.ok) {
            throw new Error('Could not load chat activity.');
        }
        return response.json();
    }

    function activityRange(counts) {
        const active = counts.filter(count => count > 0).sort((a, b) => a - b);
        const minimum = active[0] ?? 0;
        const maximum = active.at(-1) ?? 0;
        // Leave the warmer half of the scale for the busiest cells.
        const cutoff = active[Math.floor((active.length - 1) * .8)];
        const midpoint = cutoff > minimum && cutoff < maximum ? cutoff : (minimum + maximum) / 2;
        return {minimum, midpoint, maximum};
    }

    function heatPosition(count, {minimum, midpoint, maximum}) {
        if (minimum === maximum) {
            return 0;
        }
        if (count <= midpoint) {
            return .5 * (count - minimum) / (midpoint - minimum);
        }
        return .5 + .5 * (count - midpoint) / (maximum - midpoint);
    }

    function countAtPosition(position, {minimum, midpoint, maximum}) {
        return position <= .5 ? minimum + 2 * position * (midpoint - minimum) : midpoint + (2 * position - 1) * (maximum - midpoint);
    }

    function paintCell(value, range, label, jumpDate = '') {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'chat-heat-cell';
        button.tabIndex = -1;
        button.dataset.heatLabel = label;
        button.dataset.heatCount = value ? messageCount(value) : '';
        button.setAttribute('aria-label', `${label} · ${value ? messageCount(value) : 'no messages'}`);
        if (jumpDate) {
            button.dataset.chatActivityDate = jumpDate;
        }
        if (value) {
            const position = heatPosition(value, range);
            const steps = heatChannels.length - 1;
            const level = position * steps;
            const lower = Math.min(Math.floor(level), steps - 1);
            const rgb = heatChannels[lower].map((start, index) => {
                const end = heatChannels[lower + 1][index];
                return Math.round(start + (end - start) * (level - lower));
            });
            const [red, green, blue] = rgb.map(component => {
                const channel = component / 255;
                return channel <= .04045 ? channel / 12.92 : ((channel + .055) / 1.055) ** 2.4;
            });
            const luminance = .2126 * red + .7152 * green + .0722 * blue;
            button.style.backgroundColor = `rgb(${rgb.join(', ')})`;
            // Black and white have equal contrast at this luminance.
            button.style.color = luminance > .179 ? '#000' : '#fff';
            button.classList.toggle('chat-heat-peak', position >= .75);
            button.textContent = value.toLocaleString();
        }
        return button;
    }

    function setScale(scale, {minimum, maximum}) {
        const varying = maximum > minimum;
        scale.hidden = !maximum;
        scale.classList.toggle('chat-single-heat', !varying);
        scale.innerHTML = '<strong>Messages</strong><span></span><i aria-hidden="true"></i><span></span>';
        const [, low, gradient, high] = scale.children;
        low.textContent = varying ? `Low ${minimum.toLocaleString()}` : minimum.toLocaleString();
        gradient.style.background = varying ? `linear-gradient(to right, ${heatColors.join(', ')})` : heatColors[0];
        high.textContent = varying ? `High ${maximum.toLocaleString()}` : '';
    }

    function addCellNavigation(frame, rowWidth) {
        const cells = [...frame.querySelectorAll('.chat-heat-cell')];
        const initial = cells.find(cell => cell.dataset.heatCount) || cells[0];
        if (!initial) {
            return;
        }
        initial.tabIndex = 0;
        const tooltip = document.createElement('div');
        tooltip.className = 'chat-heat-tooltip';
        tooltip.setAttribute('role', 'tooltip');
        tooltip.hidden = true;
        tooltip.append(document.createElement('strong'), document.createElement('span'));
        frame.append(tooltip);

        function describe(cell) {
            tooltip.hidden = !cell;
            if (!cell) {
                return;
            }
            tooltip.firstElementChild.textContent = cell.dataset.heatLabel;
            tooltip.lastElementChild.textContent = cell.dataset.heatCount;
            const bounds = frame.getBoundingClientRect();
            const tile = cell.getBoundingClientRect();
            const left = tile.left - bounds.left + (tile.width - tooltip.offsetWidth) / 2;
            tooltip.style.left = `${Math.max(0, Math.min(left, bounds.width - tooltip.offsetWidth))}px`;
            const above = tile.top - bounds.top - tooltip.offsetHeight - 5;
            tooltip.style.top = `${above >= 0 ? above : tile.bottom - bounds.top + 5}px`;
        }

        frame.onpointerover = event => describe(event.target.closest('.chat-heat-cell'));
        frame.onpointerleave = () => describe(frame.contains(document.activeElement) ? document.activeElement : null);
        frame.onfocusin = event => {
            const cell = event.target.closest('.chat-heat-cell');
            if (!cell) {
                return;
            }
            frame.querySelector('.chat-heat-cell[tabindex="0"]').tabIndex = -1;
            cell.tabIndex = 0;
            describe(cell);
        };
        frame.onfocusout = event => {
            if (!frame.contains(event.relatedTarget)) {
                describe(null);
            }
        };
        frame.onkeydown = event => {
            const step = {ArrowUp: -rowWidth, ArrowDown: rowWidth, ArrowLeft: -1, ArrowRight: 1}[event.key];
            const index = cells.indexOf(event.target);
            if (step && index !== -1) {
                event.preventDefault();
                cells[Math.min(cells.length - 1, Math.max(0, index + step))].focus();
            }
        };
        frame.onclick = event => {
            const cell = event.target.closest('[data-chat-activity-date]');
            if (cell) {
                jumpToDate(cell.dataset.chatActivityDate);
            }
        };
    }

    async function loadWeek(card) {
        const caption = card.querySelector('.chat-activity-caption');
        try {
            const data = await fetchStats(card.dataset.chatWeek);
            const counts = Array.from({length: 24}, () => Array(7).fill(0));
            for (const {day, hour, count} of data) {
                counts[hour][day] = count;
            }
            const values = counts.flat();
            const start = data[0]?.date;
            const week = /^\d{4}-\d{2}-\d{2}$/.test(start) ? `Week of ${shortDate.format(atUTC(start))} · ` : '';
            caption.textContent = `${week}${messageCount(values.reduce((sum, count) => sum + count, 0))} · Hour of day (UTC)`;
            const range = activityRange(values);
            const grid = document.createElement('div');
            grid.className = 'chat-week-grid';
            grid.append(document.createElement('span'));
            for (const day of weekdays) {
                const label = document.createElement('strong');
                label.textContent = day.slice(0, 3);
                grid.append(label);
            }
            for (const [hour, row] of counts.entries()) {
                const time = String(hour).padStart(2, '0');
                const nextHour = String(hour + 1).padStart(2, '0');
                const hourLabel = document.createElement('span');
                hourLabel.textContent = hour % 4 === 0 ? `${time}:00` : '';
                grid.append(hourLabel);
                row.forEach((value, day) => {
                    grid.append(paintCell(value, range, `${weekdays[day]} · ${time}:00–${nextHour}:00 UTC`));
                });
            }
            const frame = card.querySelector('.chat-heat-frame');
            frame.replaceChildren(grid);
            addCellNavigation(frame, 7);
            setScale(card.querySelector('.chat-heat-scale'), range);
        } catch {
            caption.textContent = 'Could not load activity.';
        }
    }

    function renderCalendar(frame, year, counts, range) {
        const months = document.createElement('div');
        months.className = 'chat-calendar-months';
        for (let month = 0; month < 12; month += 1) {
            const start = new Date(Date.UTC(year, month, 1));
            const label = document.createElement('strong');
            label.textContent = monthLabel.format(start);
            const group = document.createElement('section');
            group.className = 'chat-calendar-month';
            const grid = document.createElement('div');
            grid.className = 'chat-month-grid';
            for (const weekday of weekdays) {
                const heading = document.createElement('span');
                heading.textContent = weekday[0];
                heading.setAttribute('aria-hidden', 'true');
                grid.append(heading);
            }
            for (let offset = 0; offset < (start.getUTCDay() + 6) % 7; offset += 1) {
                grid.append(document.createElement('span'));
            }
            const days = new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
            for (let day = 1; day <= days; day += 1) {
                const date = new Date(Date.UTC(year, month, day));
                const key = date.toISOString().slice(0, 10);
                const count = counts.get(key) || 0;
                grid.append(paintCell(count, range, fullDate.format(date), count && dates.has(key) ? key : ''));
            }
            group.append(label, grid);
            months.append(group);
        }
        frame.replaceChildren(months);
        addCellNavigation(frame, 7);
    }

    function setupYear(card) {
        const year = card.querySelector('select');
        if (!year) {
            return;
        }
        const views = [...card.querySelectorAll('[data-chat-year-view]')];
        const steps = [...card.querySelectorAll('[data-chat-year-step]')];
        const caption = card.querySelector('.chat-activity-caption');
        const calendar = card.querySelector('.chat-calendar');
        const classic = card.querySelector('.chat-classic-scroll');
        const chartElement = classic.firstElementChild;
        const scale = card.querySelector('.chat-heat-scale');
        const cache = new Map();
        let chart;
        let activeRequest = 0;

        function drawClassic(data, range) {
            const {minimum, maximum} = range;
            if (!chart) {
                chart = echarts.init(chartElement);
                chart.on('click', 'series.heatmap', event => {
                    if (dates.has(event.data[0])) {
                        jumpToDate(event.data[0]);
                    }
                });
                new ResizeObserver(() => {
                    if (chartElement.clientWidth) {
                        chart.resize();
                    }
                }).observe(chartElement);
            }
            chart.resize();
            chart.setOption({
                animation: false,
                tooltip: {
                    confine: true, position: 'top', renderMode: 'richText',
                    formatter: ({data: [date, , count]}) => `${fullDate.format(atUTC(date))}\n${messageCount(count)}`,
                },
                visualMap: {
                    min: 0, max: 1, dimension: 1, show: maximum > minimum, calculable: true,
                    range: [0, 1],
                    orient: 'horizontal', left: 'center', bottom: 5,
                    text: [`High ${maximum.toLocaleString()}`, `Low ${minimum.toLocaleString()}`],
                    formatter: position => Math.round(countAtPosition(position, range)).toLocaleString(),
                    inRange: {color: heatColors},
                },
                calendar: {
                    range: data.year, top: 30, left: 44, right: 14, cellSize: ['auto', 19],
                    dayLabel: {firstDay: 1}, yearLabel: {show: false},
                    itemStyle: {color: '#fff', borderWidth: 0},
                },
                series: [{
                    type: 'heatmap', coordinateSystem: 'calendar',
                    data: data.nb.map(([date, count]) => [date, heatPosition(count, range), count]),
                }],
            });
        }

        async function renderYear() {
            const selected = year.value;
            const request = ++activeRequest;
            const showClassic = views[1].getAttribute('aria-pressed') === 'true';
            for (const step of steps) {
                const index = year.selectedIndex + Number(step.dataset.chatYearStep);
                step.disabled = index < 0 || index >= year.options.length;
            }
            caption.textContent = 'Loading activity…';
            calendar.hidden = true;
            classic.hidden = true;
            scale.hidden = true;
            try {
                if (!cache.has(selected)) {
                    const url = new URL(card.dataset.chatYear, window.location.href);
                    url.searchParams.set('year', selected);
                    cache.set(selected, fetchStats(url).catch(error => {
                        cache.delete(selected);
                        throw error;
                    }));
                }
                const data = await cache.get(selected);
                if (request !== activeRequest) {
                    return;
                }
                const counts = new Map(data.nb);
                const values = [...counts.values()];
                const range = activityRange(values);
                const total = values.reduce((sum, count) => sum + count, 0);
                caption.textContent = `${data.year} · ${messageCount(total)} · UTC`;
                if (showClassic) {
                    classic.hidden = false;
                    drawClassic(data, range);
                    if (range.minimum === range.maximum) {
                        setScale(scale, range);
                    }
                } else {
                    calendar.hidden = false;
                    renderCalendar(calendar, data.year, counts, range);
                    setScale(scale, range);
                }
            } catch {
                if (request === activeRequest) {
                    caption.textContent = 'Could not load activity.';
                }
            }
        }

        for (const button of views) {
            button.addEventListener('click', () => {
                views.forEach(view => view.setAttribute('aria-pressed', String(view === button)));
                renderYear();
            });
        }
        for (const button of steps) {
            button.addEventListener('click', () => {
                year.selectedIndex += Number(button.dataset.chatYearStep);
                renderYear();
                if (button.disabled) {
                    year.focus();
                }
            });
        }
        year.addEventListener('change', renderYear);
        renderYear();
    }

    activity.querySelectorAll('[data-chat-week]').forEach(loadWeek);
    setupYear(activity.querySelector('[data-chat-year]'));
};
