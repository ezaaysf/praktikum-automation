/* ============================================================
   SmartPOS Nusantara — Interaksi Kasir (Vanilla JavaScript)
   ============================================================ */
document.addEventListener('DOMContentLoaded', () => {
    const productButtons = document.querySelectorAll('.product-choice');
    const cartListEl = document.querySelector('#cart-items');
    const subtotalEl = document.querySelector('#cart-subtotal');
    const discountPreviewEl = document.querySelector('#cart-discount-preview');
    const totalEl = document.querySelector('#cart-total');
    const changeEl = document.querySelector('#cart-change');
    const cartDataInput = document.querySelector('#cart-data');
    const discountTypeEl = document.querySelector('#diskon-tipe');
    const discountValueEl = document.querySelector('#diskon-nilai');
    const paymentInput = document.querySelector('#payment');
    const checkoutForm = document.querySelector('#checkout-form');
    const clearCartBtn = document.querySelector('#clear-cart-btn');
    const quickCashButtons = document.querySelectorAll('.quick-cash-btn');
    const exactCashBtn = document.querySelector('#exact-cash-btn');

    // Pencarian & filter kategori instan di halaman kasir
    const cashierSearch = document.querySelector('#cashier-search');
    const cashierCatFilter = document.querySelector('#cashier-category-filter');
    const productCols = document.querySelectorAll('.cashier-product-col');
    const emptyFilterNotice = document.querySelector('#cashier-empty-filter');

    function filterCashierProducts() {
        if (!productCols.length) return;
        const q = (cashierSearch?.value || '').trim().toLowerCase();
        const cat = cashierCatFilter?.value || '';
        let visibleCount = 0;

        productCols.forEach((col) => {
            const name = (col.dataset.search || '').toLowerCase();
            const colCat = col.dataset.category || '';
            const matchText = !q || name.includes(q);
            const matchCat = !cat || colCat === cat;
            const visible = matchText && matchCat;
            col.classList.toggle('d-none', !visible);
            if (visible) visibleCount++;
        });

        if (emptyFilterNotice) {
            emptyFilterNotice.classList.toggle('d-none', visibleCount > 0);
        }
    }

    if (cashierSearch) cashierSearch.addEventListener('input', filterCashierProducts);
    if (cashierCatFilter) cashierCatFilter.addEventListener('change', filterCashierProducts);

    if (!cartListEl || !checkoutForm) return;

    const cart = {};
    const formatRupiah = (n) => 'Rp' + Math.max(0, Number(n) || 0).toLocaleString('id-ID');

    function calculateSummary() {
        let subtotal = 0;
        Object.values(cart).forEach((item) => {
            subtotal += item.price * item.qty;
        });

        const tipe = discountTypeEl ? discountTypeEl.value : 'NOMINAL';
        let nilai = Math.max(0, parseInt(discountValueEl?.value || '0', 10) || 0);
        let diskonNominal = 0;

        if (tipe === 'PERSEN') {
            if (nilai > 100) nilai = 100;
            diskonNominal = Math.floor((subtotal * nilai) / 100);
        } else {
            diskonNominal = Math.min(nilai, subtotal);
        }

        const total = Math.max(0, subtotal - diskonNominal);
        const bayar = parseInt(paymentInput?.value || '0', 10) || 0;
        const kembalian = bayar - total;

        return { subtotal, diskonNominal, total, bayar, kembalian };
    }

    function updateProductHighlights() {
        productButtons.forEach((btn) => {
            const id = btn.dataset.id;
            const badge = btn.querySelector('.in-cart-badge');
            if (cart[id]) {
                btn.classList.add('in-cart');
                if (badge) {
                    badge.textContent = `${cart[id].qty} di keranjang`;
                    badge.classList.remove('d-none');
                }
            } else {
                btn.classList.remove('in-cart');
                if (badge) badge.classList.add('d-none');
            }
        });
    }

    function renderTotals() {
        const { subtotal, diskonNominal, total, bayar, kembalian } = calculateSummary();
        if (subtotalEl) subtotalEl.textContent = formatRupiah(subtotal);
        if (discountPreviewEl) discountPreviewEl.textContent = `- ${formatRupiah(diskonNominal)}`;
        if (totalEl) totalEl.textContent = formatRupiah(total);

        if (changeEl) {
            if (paymentInput && paymentInput.value.trim() !== '') {
                if (kembalian < 0) {
                    changeEl.textContent = `Kurang ${formatRupiah(Math.abs(kembalian))}`;
                    changeEl.className = 'fw-bold text-danger';
                } else {
                    changeEl.textContent = formatRupiah(kembalian);
                    changeEl.className = 'fw-bold text-success';
                }
            } else {
                changeEl.textContent = 'Rp0';
                changeEl.className = 'fw-bold text-muted';
            }
        }
    }

    function renderCart() {
        const items = Object.values(cart);
        cartListEl.innerHTML = '';

        if (!items.length) {
            cartListEl.innerHTML = `
                <div class="empty-state py-4">
                    <i class="bi bi-cart-x"></i>
                    <div class="fw-semibold">Keranjang masih kosong</div>
                    <small>Klik produk di sebelah kiri untuk mulai transaksi.</small>
                </div>`;
        } else {
            items.forEach((item) => {
                const row = document.createElement('div');
                row.className = 'cart-line d-flex justify-content-between align-items-center gap-2';
                row.innerHTML = `
                    <div class="flex-grow-1">
                        <div class="fw-semibold">${item.name}</div>
                        <small class="text-muted">${formatRupiah(item.price)} × ${item.qty} = <strong>${formatRupiah(item.price * item.qty)}</strong></small>
                    </div>
                    <div class="qty-control d-flex align-items-center gap-1">
                        <button type="button" class="btn btn-sm btn-outline-secondary" data-dec="${item.id}" title="Kurangi">−</button>
                        <span class="px-2 fw-bold">${item.qty}</span>
                        <button type="button" class="btn btn-sm btn-outline-secondary" data-inc="${item.id}" title="Tambah">+</button>
                        <button type="button" class="btn btn-sm btn-outline-danger ms-1" data-remove="${item.id}" title="Hapus"><i class="bi bi-trash"></i></button>
                    </div>`;
                cartListEl.append(row);
            });
        }

        cartDataInput.value = items.map((i) => `${i.id}:${i.qty}`).join(',');
        updateProductHighlights();
        renderTotals();
    }

    productButtons.forEach((btn) => {
        btn.addEventListener('click', () => {
            const id = btn.dataset.id;
            const stock = Number(btn.dataset.stock);
            if (!cart[id]) {
                cart[id] = {
                    id,
                    name: btn.dataset.name,
                    price: Number(btn.dataset.price),
                    qty: 0,
                    stock,
                };
            }
            if (cart[id].qty < cart[id].stock) {
                cart[id].qty += 1;
            } else {
                alert(`Stok "${cart[id].name}" maksimal ${cart[id].stock} unit.`);
            }
            renderCart();
        });
    });

    cartListEl.addEventListener('click', (e) => {
        const decBtn = e.target.closest('[data-dec]');
        const incBtn = e.target.closest('[data-inc]');
        const remBtn = e.target.closest('[data-remove]');

        if (decBtn) {
            const id = decBtn.dataset.dec;
            if (cart[id]) {
                cart[id].qty -= 1;
                if (cart[id].qty <= 0) delete cart[id];
                renderCart();
            }
        } else if (incBtn) {
            const id = incBtn.dataset.inc;
            if (cart[id]) {
                if (cart[id].qty < cart[id].stock) {
                    cart[id].qty += 1;
                } else {
                    alert(`Stok "${cart[id].name}" hanya tersedia ${cart[id].stock} unit.`);
                }
                renderCart();
            }
        } else if (remBtn) {
            const id = remBtn.dataset.remove;
            delete cart[id];
            renderCart();
        }
    });

    if (clearCartBtn) {
        clearCartBtn.addEventListener('click', () => {
            if (!Object.keys(cart).length) return;
            if (confirm('Kosongkan seluruh keranjang belanja?')) {
                Object.keys(cart).forEach((key) => delete cart[key]);
                if (discountValueEl) discountValueEl.value = 0;
                if (paymentInput) paymentInput.value = '';
                renderCart();
            }
        });
    }

    if (discountTypeEl) discountTypeEl.addEventListener('change', renderTotals);
    if (discountValueEl) discountValueEl.addEventListener('input', renderTotals);
    if (paymentInput) paymentInput.addEventListener('input', renderTotals);

    quickCashButtons.forEach((btn) => {
        btn.addEventListener('click', () => {
            if (!paymentInput) return;
            const current = parseInt(paymentInput.value || '0', 10) || 0;
            paymentInput.value = current + Number(btn.dataset.amount);
            renderTotals();
        });
    });

    if (exactCashBtn) {
        exactCashBtn.addEventListener('click', () => {
            if (!paymentInput) return;
            const { total } = calculateSummary();
            paymentInput.value = total;
            renderTotals();
        });
    }

    checkoutForm.addEventListener('submit', (e) => {
        if (!Object.keys(cart).length) {
            e.preventDefault();
            alert('Keranjang masih kosong. Pilih minimal satu produk terlebih dahulu.');
            return;
        }

        const { subtotal, total, bayar } = calculateSummary();
        const tipe = discountTypeEl ? discountTypeEl.value : 'NOMINAL';
        const nilai = parseInt(discountValueEl?.value || '0', 10) || 0;

        if (tipe === 'PERSEN' && nilai > 100) {
            e.preventDefault();
            alert('Diskon persentase tidak boleh lebih dari 100%.');
            return;
        }
        if (tipe === 'NOMINAL' && nilai > subtotal) {
            e.preventDefault();
            alert('Diskon nominal tidak boleh melebihi subtotal transaksi.');
            return;
        }
        if (bayar < total) {
            e.preventDefault();
            alert(`Jumlah bayar kurang. Total yang harus dibayar adalah ${formatRupiah(total)}.`);
        }
    });

    renderCart();
});
