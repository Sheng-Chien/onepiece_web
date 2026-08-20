import {cart, addToCart, getCartNum} from "../cart.js";
import {cards} from "../products.js";
export const carts = [];
// DOM 載入完成後執行
              //  $(function() {

                // 點擊按鈕，頁面滑到最上方
                  //  $("#up_icon").on("click", function(e) {
                       // e.preventDefault();
                       // $('html, body').animate({
                        //scrollTop: 0
                       // }, 1500);
                   // });

               // });

               // AOS.init();






let cardslist = "";
cards.forEach((cards) => {
    cardslist += `
     <div class="products">
                <img src="${cards.productsImg}" alt="${cards.productsName}">
                <h3 class="product-name"><strong>${cards.productsName}</strong></h3>
                <div class="oneContent">
                    <p class="product-price"><strong>${cards.productsPrice}</strong></p>
                    <img 
                    data-products-name=${cards.productsName}
                    data-products-price=${cards.productsPrice}
                    data-products-id=${cards.id}
                    class="addCart" 
                    src="${cards.cartImg}" alt="購物車">               
                 </div>            
            </div>
    `
});

document.querySelector(".productsContainer").innerHTML = cardslist;
document.querySelectorAll(".addCart").forEach((button)=>{
    button.addEventListener("click",(e)=>{
           e.preventDefault();         
           const productsId = button.dataset.productsId;
           addToCart(productsId,button,carts);
           const cartNum = getCartNum(carts)
           document.querySelector(".cartAmount").innerHTML = cartNum;
          
          
           console.log(carts) 
    });
});

