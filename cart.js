//import {carts} from "../shop.js" 不能直接這樣引入.直接把carts都丟掉函數的回傳值
export let cart = JSON.parse(localStorage.getItem("cart"));
if (!cart){
     cart = [];
}


function updateStorage(){
    localStorage.setItem("cart",JSON.stringify(cart)); 
}


export function addToCart(productsId,button,carts,cart){
     let cartItem;
     carts.forEach((item) =>{
                if(item.id === productsId){
                    cartItem = item;
                }
           });
           if (cartItem){
                cartItem.num +=1;
           }else{
             carts.push({
             id:button.dataset.productsId,
             num:1,

            });
           }
      updateStorage();
}

export function getCartNum(carts){
      let cartNum = 0;
           carts.forEach((item) => {
                cartNum += item.num;
           })  
        return cartNum; 
}
export function deleteFromCart(productId){
     const newCart = [];
     cart.forEach((item) => {
          if(item.id !== productId){
               newCart.push(item);
          }
            
     });
   cart = newCart;
   updateStorage();
}
