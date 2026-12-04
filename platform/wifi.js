(()=>{
let snapshot;
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const rows=items=>items.map(([name,value])=>`<dt>${esc(name)}</dt><dd>${esc(value||'未设置')}</dd>`).join('');
async function api(path,data){const token=document.cookie.split('; ').find(s=>s.startsWith('edge_xsrf='));const response=await fetch('/api/'+path,{method:data===undefined?'GET':'POST',headers:{'Content-Type':'application/json','X-XSRFToken':decodeURIComponent((token||'=').split('=').slice(1).join('='))},body:data===undefined?undefined:JSON.stringify(data)});if(response.status===401){location.href='/login?next='+encodeURIComponent('/wifi');throw Error('请重新登录')}const value=await response.json();if(!response.ok)throw Error(value.error||'操作失败');return value}
let data,chosenDevice='',chosenAP='',busy=false,loading=false,lastMessage='';
const el=id=>document.querySelector('#wifi-'+id);
function message(text,error=false){el('notice').hidden=!text;el('notice').textContent=text;el('notice').className=error?'error':'success'}
function device(){return data?.devices.find(d=>d.name===chosenDevice)}
function accessPoint(){return device()?.access_points.find(ap=>ap.bssid===chosenAP)}
function render(){
 const d=device(),ap=accessPoint(),op=data?.operation||{},running=['queued','connecting'].includes(op.phase),admin=!!snapshot?.admin;
 el('status').textContent=!data?.available?'没有识别到无线网卡':data.radio!=='enabled'?'Wi-Fi 无线开关已关闭':running?'正在连接 '+op.ssid+'，请稍候…':d?.connected?'已连接 '+(d.ssid||'无线网络')+' · '+d.band:'无线网卡已就绪，尚未连接路由器';
 el('current').innerHTML=rows([['无线网卡',d?.name],['当前热点',d?.ssid],['频段',d?.band],['信号强度',d?.signal==null?'':d.signal+'%'],['无线 IP',d?.addresses.map(a=>a.cidr).join('、')],['无线网关',d?.gateway],['DNS 服务器',d?.dns.join('、')]]);
 const ip=d?.connected&&d.addresses[0]?.ip;el('address').hidden=!ip;el('address').href=ip?'https://'+ip+'/':'#';
 el('fields').disabled=busy||running||!admin||!d||data.radio!=='enabled';el('scan').disabled=busy||running||!admin||!d||data.radio!=='enabled';
 el('disconnect').disabled=busy||running||!admin||!d?.connected;el('connect').disabled=!ap||['enterprise','unsupported'].includes(ap.kind);
 el('password-label').hidden=ap?.kind==='open';el('password').required=!!ap&&ap.kind!=='open';
 el('permission').textContent=admin?'Wi-Fi 使用路由器 DHCP 分配地址，连接成功后保存为开机自动连接。有线 IP 配置保持不变。':'当前账号可以查看无线状态；扫描、连接和断开由管理员操作。';
 const key=(op.id||'')+':'+op.phase+':'+op.at;
 if(op.message&&key!==lastMessage){lastMessage=key;message(op.message,op.phase==='failed')}
}
function update(value){
 data=value;if(!data.devices.some(d=>d.name===chosenDevice))chosenDevice=data.devices[0]?.name||'';
 el('device').innerHTML=data.devices.map(d=>`<option value="${esc(d.name)}" ${d.name===chosenDevice?'selected':''}>${esc(d.name)}</option>`).join('');
 const aps=device()?.access_points||[];
 if(!aps.some(ap=>ap.bssid===chosenAP))chosenAP=aps.find(ap=>ap.active)?.bssid||'';
 el('network').innerHTML='<option value="">请选择附近的 Wi-Fi</option>'+aps.map(ap=>`<option value="${esc(ap.bssid)}" ${ap.bssid===chosenAP?'selected':''}>${esc(ap.ssid)} · ${esc(ap.band)} · ${ap.signal}% · ${esc(ap.security)}${ap.active?' · 已连接':''}</option>`).join('');render();
}
async function refresh(){if(loading||busy)return;loading=true;try{if(!snapshot){snapshot=await api('state');document.querySelector('#who').textContent=snapshot.user||''}update(await api('wifi'))}catch(error){message('无法读取无线状态：'+error.message,true)}finally{loading=false}}
el('device').onchange=()=>{chosenDevice=el('device').value;chosenAP='';el('password').value='';update(data)};
el('network').onchange=()=>{chosenAP=el('network').value;el('password').value='';render()};
el('show-password').onchange=()=>{el('password').type=el('show-password').checked?'text':'password'};
el('scan').onclick=async()=>{if(busy)return;busy=true;render();message('正在扫描附近的 2.4 GHz / 5 GHz 热点…');try{update(await api('wifi/scan',{device:chosenDevice}));message('扫描完成，请选择热点并输入密码')}catch(error){message(error.message,true)}finally{busy=false;render()}};
el('form').onsubmit=async event=>{event.preventDefault();if(busy||!accessPoint())return;const payload={device:chosenDevice,bssid:chosenAP,password:el('password').value};busy=true;el('password').value='';el('password').type='password';el('show-password').checked=false;render();try{const operation=await api('wifi/connect',payload);data.operation=operation;message('正在连接 '+operation.ssid+'，请等待实际连接和 IP 检查完成')}catch(error){message(error.message,true)}finally{payload.password='';busy=false;render()}};
el('disconnect').onclick=async()=>{if(busy)return;busy=true;render();try{update(await api('wifi/disconnect',{device:chosenDevice}));message('Wi-Fi 已断开')}catch(error){message(error.message,true)}finally{busy=false;render()}};
refresh();setInterval(refresh,5000);
})();
