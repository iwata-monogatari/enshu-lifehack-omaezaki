import { datedAssets } from './notice-dates.mjs';
import {withNetwork} from './shared/site-network/network-directory.mjs';
export default {
  fetch(request,env,ctx) {
    return withNetwork({request,waitUntil:promise=>ctx.waitUntil(promise)},()=>datedAssets(request,env));
  }
};
