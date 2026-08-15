/**
 * Shared behaviour used on (almost) every page of the site.
 *
 * Extracted here during the Django migration (step 5 of the cart
 * integration plan) because every legacy HTML page used to copy/paste
 * the exact same inline <script> block for:
 *   - the "scroll to top" button (#up_icon)
 *   - initialising the AOS ("Animate On Scroll") library
 *   - the right-hand filter drawer used on love.html / recommend.html / trips.html
 *
 * Loaded once from base.html so every page gets this behaviour for free.
 */
$(function () {
    // Scroll smoothly back to the top of the page.
    $("#up_icon").on("click", function (e) {
        e.preventDefault();
        $("html, body").animate({ scrollTop: 0 }, 1500);
    });

    // Toggle the right-hand search/filter drawer (only present on
    // love.html / recommend.html / trips.html; harmless no-op elsewhere
    // since jQuery simply won't find any matching elements).
    $("#search_icon img").on("click", function () {
        $("div.right_sidebar").toggleClass("-open");
    });

    $("div.btn_drawer").on("click", function () {
        $("div.right_sidebar").toggleClass("-open");
    });

    // Keep the nav's cart-count badge in sync on every page, not just
    // shop.html/checkout.html (step 6 of the cart integration plan).
    refreshCartCount();
});

// AOS ("Animate On Scroll") powers the data-aos="..." fade/zoom effects
// used throughout the site; every page needs this call once the library
// (loaded in base.html) is ready.
AOS.init();

// ---------------------------------------------------------------------------
// Cart API helpers (step 6) shared by shop.js / checkout.js.
//
// Declared as plain top-level functions (not inside an ES module) so they
// attach to `window` and are usable from shop.js/checkout.js, which are
// loaded as `type="module"` further down the page.
// ---------------------------------------------------------------------------

/**
 * Read Django's `csrftoken` cookie so it can be sent back as the
 * `X-CSRFToken` header on POST requests to the cart API.
 * The cookie is guaranteed to exist because shop_page/checkout_page are
 * decorated with `@ensure_csrf_cookie` in shop/views.py.
 */
function getCsrfToken() {
    const match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    return match ? decodeURIComponent(match[1]) : "";
}

/** Fetch the current cart's total item count and update every `.cartAmount` badge. */
function refreshCartCount() {
    fetch("/api/cart/", { credentials: "same-origin" })
        .then((res) => res.json())
        .then((data) => {
            document.querySelectorAll(".cartAmount").forEach((el) => {
                el.textContent = data.total_quantity;
            });
        })
        .catch(() => {
            // Non-critical (e.g. offline); the badge just keeps its previous value.
        });
}
