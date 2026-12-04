const dayFormat = new Intl.DateTimeFormat('en-GB', {day: 'numeric', month: 'short', timeZone: 'UTC'});
const fullDateFormat = new Intl.DateTimeFormat('en-GB', {day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC'});
const calendarTitle = new Intl.DateTimeFormat('en-GB', {month: 'long', year: 'numeric', timeZone: 'UTC'});

export function dateShift(value, days) {
    const date = new Date(value + 'T00:00:00Z');
    date.setUTCDate(date.getUTCDate() + days);
    return date.toISOString().slice(0, 10);
}

export function formatDate(value, year = false) {
    return (year ? fullDateFormat : dayFormat).format(new Date(value + 'T00:00:00Z'));
}

export function dateLabel(start, end) {
    if (start === end) {
        return formatDate(start, true);
    }
    const showStartYear = start.slice(0, 4) !== end.slice(0, 4);
    return `${formatDate(start, showStartYear)} – ${formatDate(end, true)}`;
}

export function createDatePicker(root, {today, onSelect}) {
    const byId = (id) => root.querySelector('#' + id);

    const dateTrigger = byId('date-trigger');
    const datePicker = byId('date-picker');
    const calendarMonths = byId('calendar-months');
    const monthJump = byId('month-jump');
    const narrowCalendar = window.matchMedia('(max-width: 690px)');
    const quickRanges = [...datePicker.querySelectorAll('.preset')];
    const selectionModes = [...byId('picker-mode').querySelectorAll('button')];

    let startDate = '';
    let stopDate = '';
    let monthInView = '';
    let selectionMode = 'range';
    let pendingStart = '';
    let calendarFocus = '';

    function update(start, end) {
        startDate = start;
        stopDate = end;
        const period = dateLabel(startDate, stopDate);
        byId('activity-period').textContent = period;
        dateTrigger.setAttribute('aria-label', `Date range, ${period}`);
        for (const preset of quickRanges) {
            const end = dateShift(today, Number(preset.dataset.offset));
            const active = stopDate === end && startDate === dateShift(end, 1 - Number(preset.dataset.days));
            preset.setAttribute('aria-pressed', String(active));
        }
    }

    function monthShift(value, amount) {
        const date = new Date(value + 'T00:00:00Z');
        date.setUTCMonth(date.getUTCMonth() + amount, 1);
        return date.toISOString().slice(0, 10);
    }

    function drawCalendar() {
        const lastMonth = narrowCalendar.matches ? monthInView : monthShift(monthInView, 1);
        const lastMonthEnd = monthShift(lastMonth, 1);
        if (calendarFocus < monthInView || calendarFocus >= lastMonthEnd) {
            calendarFocus = monthInView;
        }
        monthJump.value = monthInView.slice(0, 7);
        for (const mode of selectionModes) {
            mode.setAttribute('aria-pressed', String(mode.dataset.mode === selectionMode));
        }
        byId('picker-instruction').textContent = pendingStart
            ? `Start date ${formatDate(pendingStart)}. Select an end date.`
            : selectionMode === 'single' ? 'Select a day.' : 'Select a start and end date.';

        calendarMonths.innerHTML = [monthInView, monthShift(monthInView, 1)].map((month) => {
            const title = calendarTitle.format(new Date(month + 'T00:00:00Z'));
            const offset = (new Date(month + 'T00:00:00Z').getUTCDay() + 6) % 7;
            const daysInMonth = Number(dateShift(monthShift(month, 1), -1).slice(-2));
            const weekdayMarkup = ['Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa', 'Su']
                .map((weekday) => `<span class="calendar-weekday" aria-hidden="true">${weekday}</span>`).join('');
            const days = Array.from({length: 42}, (_, index) => {
                const dayInMonth = index - offset + 1;
                if (dayInMonth < 1 || dayInMonth > daysInMonth) {
                    return '<span class="calendar-spacer" aria-hidden="true"></span>';
                }
                const date = dateShift(month, dayInMonth - 1);
                const isToday = date === today;
                const active = pendingStart ? date === pendingStart : date >= startDate && date <= stopDate;
                const edge = pendingStart ? date === pendingStart : date === startDate || date === stopDate;
                const classes = ['calendar-day', isToday && 'today', active && 'in-range', edge && 'range-edge'].filter(Boolean).join(' ');
                return `<button type="button" class="${classes}" data-date="${date}" aria-label="${formatDate(date, true)}" aria-pressed="${active}" ${isToday ? 'aria-current="date"' : ''} tabindex="${date === calendarFocus ? 0 : -1}">${dayInMonth}</button>`;
            }).join('');
            return `<div class="calendar-month" aria-label="${title}"><h4>${title}</h4><div class="calendar-grid">${weekdayMarkup}${days}</div></div>`;
        }).join('');
    }

    function focusCalendarDay() {
        calendarMonths.querySelector(`[data-date="${calendarFocus}"]`)?.focus({preventScroll: true});
    }

    function closePicker(restoreFocus = false) {
        datePicker.hidden = true;
        dateTrigger.setAttribute('aria-expanded', 'false');
        if (restoreFocus) {
            dateTrigger.focus();
        }
    }

    function openPicker() {
        monthInView = startDate.slice(0, 7) + '-01';
        calendarFocus = startDate;
        selectionMode = startDate === stopDate ? 'single' : 'range';
        pendingStart = '';
        datePicker.hidden = false;
        dateTrigger.setAttribute('aria-expanded', 'true');
        drawCalendar();
        focusCalendarDay();
    }

    function chooseDates(start, end) {
        closePicker(true);
        onSelect(start, end);
    }

    dateTrigger.addEventListener('click', () => {
        if (datePicker.hidden) {
            openPicker();
        } else {
            closePicker();
        }
    });

    byId('picker-close').addEventListener('click', () => closePicker(true));

    document.addEventListener('click', (event) => {
        const path = event.composedPath();
        if (!datePicker.hidden && !path.includes(datePicker) && !path.includes(dateTrigger)) {
            closePicker();
        }
    });

    document.addEventListener('keydown', (event) => {
        if (!datePicker.hidden && event.key === 'Escape') {
            event.preventDefault();
            closePicker(true);
        }
    });

    for (const preset of quickRanges) {
        preset.addEventListener('click', () => {
            const end = dateShift(today, Number(preset.dataset.offset));
            chooseDates(dateShift(end, 1 - Number(preset.dataset.days)), end);
        });
    }

    for (const mode of selectionModes) {
        mode.addEventListener('click', () => {
            selectionMode = mode.dataset.mode;
            pendingStart = '';
            drawCalendar();
        });
    }

    for (const [control, direction] of [['previous-month', -1], ['next-month', 1]]) {
        byId(control).addEventListener('click', () => {
            monthInView = monthShift(monthInView, direction);
            calendarFocus = monthInView;
            drawCalendar();
        });
    }

    monthJump.addEventListener('change', () => {
        if (monthJump.value && monthJump.validity.valid) {
            monthInView = monthJump.value + '-01';
            calendarFocus = monthInView;
            drawCalendar();
        }
    });

    narrowCalendar.addEventListener('change', () => {
        if (!datePicker.hidden) {
            drawCalendar();
        }
    });

    calendarMonths.addEventListener('click', (event) => {
        const day = event.target.closest('[data-date]');
        if (!day) {
            return;
        }
        const date = day.dataset.date;
        if (selectionMode === 'single') {
            chooseDates(date, date);
        } else if (pendingStart) {
            const [start, end] = [pendingStart, date].sort();
            chooseDates(start, end);
        } else {
            pendingStart = date;
            calendarFocus = date;
            drawCalendar();
            focusCalendarDay();
        }
    });

    function previewDateRange(date) {
        const [start, end] = [pendingStart, date].sort();
        for (const day of calendarMonths.querySelectorAll('.calendar-day')) {
            day.classList.toggle('range-preview', Boolean(date) && day.dataset.date >= start && day.dataset.date <= end);
        }
    }

    calendarMonths.addEventListener('pointerover', (event) => {
        const day = event.target.closest('[data-date]');
        if (pendingStart && day) {
            previewDateRange(day.dataset.date);
        }
    });

    calendarMonths.addEventListener('pointerleave', () => {
        if (pendingStart) {
            previewDateRange('');
        }
    });

    calendarMonths.addEventListener('keydown', (event) => {
        const offset = {ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7}[event.key];
        const day = event.target.closest('[data-date]');
        if (!offset || !day) {
            return;
        }
        event.preventDefault();
        calendarFocus = dateShift(day.dataset.date, offset);
        const newMonth = calendarFocus.slice(0, 7) + '-01';
        const lastVisibleMonth = narrowCalendar.matches ? monthInView : monthShift(monthInView, 1);
        if (newMonth < monthInView || newMonth > lastVisibleMonth) {
            monthInView = newMonth;
        }
        drawCalendar();
        if (pendingStart) {
            previewDateRange(calendarFocus);
        }
        focusCalendarDay();
    });

    return { update };
}
