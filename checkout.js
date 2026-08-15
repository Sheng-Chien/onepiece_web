import {cart, deleteFromCart} from "../cart.js";
import {cards} from "../products.js";
let html;
cart.forEach((item) => {
    const productId = item.id;
    let cartItem;
    cards.forEach((product)=>{
        if(product.id === productId){
            cartItem = product;
        }
    
    });

    html += `
   
                        <div class="item_words js-product-row-${cartItem.id}">
                            <div class="tripwords"><img src="${cartItem.productsImg}" alt="四皇紅髮香克斯"></div>
                            <div class="trip_address">
                                <div>${cartItem.productsName}</div>
                                <div>${cartItem.productsPrice}</div>
                                <select class="select">
                                    <option>${item.num}</option>
                                    
                                </select>              
                                <button data-product-id=${cartItem.id} class="delete">刪除</button>
                                <div>-------------------------</div>
                                <div>運送方式</div>
                                <div>
                                    <input class="form-check-input" type="radio" name="${cartItem.id}" id="flexRadioDefault1" checked>
                                    <label class="form-check-label" for="flexRadioDefault1">
                                    自行取貨 $0
                                    </label>
                                </div>
                                <div>
                                    <input class="form-check-input" type="radio" name="${cartItem.id}" id="flexRadioDefault2">
                                    <label class="form-check-label" for="flexRadioDefault2">
                                    超商取貨$60
                                    </label>
                                </div>
                                <div>
                                    <input class="form-check-input" type="radio" name="${cartItem.id}" id="flexRadioDefault3">
                                    <label class="form-check-label" for="flexRadioDefault3">
                                    宅配到家$120
                                    </label>
                                </div>
                            </div>
                            
                        </div>

    `;
 
});

document.querySelector(".productsList").innerHTML = html;

/*刪除功能*/
document.querySelectorAll(".delete").forEach((button) => {
    button.addEventListener("click",() =>{
        const productId = button.dataset.productId;
        deleteFromCart(productId);
        document.querySelector(`.js-product-row-${productId}`).remove();

    })
} )
