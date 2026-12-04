function versionInfo(raw){
 raw=raw&&typeof raw==='object'?raw:{};
 function fields(text){const pairs=Object.create(null);for(const line of String(text||'').split(/\r?\n/)){const pos=line.indexOf('=');if(pos>0&&!line.trim().startsWith('#'))pairs[line.slice(0,pos).trim()]=line.slice(pos+1).trim()}return pairs}
 function pair(value){const match=String(value||'').match(/^\[([^:\]]+):([^\]]+)\]$/);return match?{internal:match[1],release:match[2]}:{internal:'',release:''}}
 const firmware=fields(raw['firmware/version.info']),driver=fields(raw['driver/version.info']),cann=fields(raw.CANN);
 const toolkit=pair(cann.toolkit_running_version),firmwareVersion=firmware.Version||firmware.version||'',driverVersion=raw['NPU 驱动']||driver.Version||driver.version||'';
 const cards=[['NPU 固件版本',firmwareVersion,'昇腾固件发布版本'],['NPU 驱动版本',driverVersion,'驱动程序版本'],['CANN 工具包',toolkit.release,toolkit.internal?'内部版本 '+toolkit.internal:'工具链发布版本']];
 const components=[['toolkit','工具包'],['runtime','运行时'],['compiler','编译器'],['opp','算子库'],['opp_kernel','算子内核'],['hccl','集合通信'],['aoe','自动调优'],['ncs','服务组件']];
 const rows=components.filter(([key])=>cann[key+'_running_version']).map(([key,label])=>{const version=pair(cann[key+'_running_version']);return `<tr><td>${esc(label)}</td><td>${esc(version.release||'未读取')}</td><td>${esc(version.internal||'未读取')}</td></tr>`}).join('');
 const source=Object.entries(raw).map(([key,value])=>`<strong>${esc(key)}</strong><pre>${esc(value)}</pre>`).join('');
 return `<h3>软件与固件版本</h3><div class="version-cards">${cards.map(([label,value,caption])=>`<div class="version-card"><div class="version-label">${esc(label)}</div><div class="version-value">${esc(value||'未读取')}</div><div class="version-caption">${esc(caption)}</div></div>`).join('')}</div>${rows?`<div class="table-wrap"><table class="version-table"><thead><tr><th>CANN 组件</th><th>发行版本</th><th>内部版本</th></tr></thead><tbody>${rows}</tbody></table></div>`:'<p class="small">尚未读取到 CANN 组件版本。</p>'}<div class="version-source">版本取自本机固件、驱动和 CANN 配置文件。</div><details class="version-raw"><summary>查看原始版本记录</summary>${source||'<p>暂无记录</p>'}</details>`;
}
