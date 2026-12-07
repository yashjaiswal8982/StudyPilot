/* StudyPilot client-side interactions (Vanilla JS) */

document.addEventListener("DOMContentLoaded", () => {
    // Mobile sidebar drawer toggle
    const sidebar = document.getElementById("app-sidebar");
    const menuToggle = document.getElementById("mobile-menu-toggle");

    if (sidebar && menuToggle) {
        menuToggle.addEventListener("click", () => {
            const isOpen = sidebar.classList.toggle("open");
            menuToggle.setAttribute("aria-expanded", String(isOpen));
        });

        document.addEventListener("click", (event) => {
            if (
                sidebar.classList.contains("open") &&
                !sidebar.contains(event.target) &&
                !menuToggle.contains(event.target)
            ) {
                sidebar.classList.remove("open");
                menuToggle.setAttribute("aria-expanded", "false");
            }
        });
    }

    // Collapsible inline panels (e.g., Quick Mission on Dashboard)
    document.querySelectorAll("[data-toggle-target]").forEach((trigger) => {
        trigger.addEventListener("click", () => {
            const targetId = trigger.getAttribute("data-toggle-target");
            const panel = targetId ? document.getElementById(targetId) : null;
            if (!panel) return;
            const isHidden = panel.style.display === "none" || getComputedStyle(panel).display === "none";
            panel.style.display = isHidden ? "block" : "none";
        });
    });

    // Dismissible flash alerts
    document.querySelectorAll("[data-dismiss-alert]").forEach((btn) => {
        btn.addEventListener("click", () => {
            const alertEl = btn.closest(".alert");
            if (alertEl) {
                alertEl.remove();
            }
        });
    });

    // Confirmation prompts for destructive actions
    document.querySelectorAll("[data-confirm]").forEach((el) => {
        el.addEventListener("click", (event) => {
            const msg = el.getAttribute("data-confirm");
            if (msg && !window.confirm(msg)) {
                event.preventDefault();
            }
        });
    });
});
