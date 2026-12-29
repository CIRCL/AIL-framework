document.addEventListener('click', event => {
    document.querySelectorAll('[data-correlation-popover][open]').forEach(details => {
        if (!details.contains(event.target)) {
            details.open = false;
        }
    });
});

document.addEventListener('keydown', event => {
    if (event.key === 'Escape') {
        document.querySelectorAll('[data-correlation-popover][open]').forEach(details => {
            details.open = false;
            details.querySelector('summary').focus();
        });
    }
});
