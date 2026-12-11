const original = {fetch:(request,env)=>env.ASSETS.fetch(request)};
import {withNetwork} from './shared/site-network/network-directory.mjs';
export default {
  ...original,
  fetch(request,env,ctx) {
    return withNetwork({request,waitUntil:promise=>ctx.waitUntil(promise)},()=>original.fetch(request,env,ctx));
  }
};
