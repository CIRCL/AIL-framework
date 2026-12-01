'use strict';

window.setupChatList = function setupChatList(element, messages = {}) {
    const label = element.dataset.chatChannels;
    const controls = element.closest('.chat-channel-directory').querySelector('[data-chat-channel-controls]');
    const search = controls.querySelector('[data-chat-channel-search]');
    const sort = controls.querySelector('[data-chat-channel-sort]');
    const pageSize = controls.querySelector('[data-chat-channel-page-size]');
    const hiddenColumns = Array.from(element.tHead.rows[0].cells).slice(1).map(cell => cell.cellIndex);

    function sortOrder() {
        const [column, direction] = sort.value.split(':');
        return [[Number(column), direction]];
    }

    const table = $(element).DataTable({
        autoWidth: false,
        dom: 't<"chat-channel-pagination"ip>',
        pageLength: Number(pageSize.value),
        order: sortOrder(),
        columnDefs: [{targets: hiddenColumns, visible: false}],
        language: {
            info: '_START_–_END_ of _TOTAL_ ' + label,
            infoEmpty: '0 ' + label,
            infoFiltered: '(filtered from _MAX_)',
            zeroRecords: 'No matching ' + label + '.',
            ...messages,
        },
    });
    search.addEventListener('input', () => table.search(search.value).draw());
    sort.addEventListener('change', () => table.order(sortOrder()).draw());
    pageSize.addEventListener('change', () => table.page.len(Number(pageSize.value)).draw());
    controls.hidden = false;
    return table;
};
