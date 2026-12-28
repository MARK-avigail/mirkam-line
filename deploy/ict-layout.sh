set -eu
for part in sip_profiles/provider dialplan/provider directory/account; do
  found=0
  for base in /usr/ictcore/etc/freeswitch /etc/ictcore/freeswitch /opt/ictcore/etc/freeswitch /usr/local/ictcore/etc/freeswitch /var/www/ictcore/etc/freeswitch /etc/freeswitch /usr/local/freeswitch/conf; do
    dir="$base/$part"
    [ -d "$dir" ] && [ -r "$dir" ] && [ -x "$dir" ] || continue
    found=1
    count=0
    for file in "$dir"/*.xml; do
      if [ -f "$file" ] && [ -s "$file" ]; then count=$((count+1)); fi
    done
    echo "$part $base $count"
  done
  if [ "$found" = 0 ]; then echo "$part UNKNOWN"; fi
done
fs=$(command -v fs_cli || true)
if [ -z "$fs" ]; then fs=/usr/local/freeswitch/bin/fs_cli; fi
"$fs" -x "sofia status" 2>/dev/null | awk '$2=="profile"{n++;if($1=="ictcore")i=1;if($4=="RUNNING"){r++;if($1=="ictcore")a=1}} END{if(!n)print "PROFILES_UNKNOWN";else print "RUNNING_PROFILES",r+0,"ICTCORE",(a?"RUNNING":i?"NOT_RUNNING":"NOT_LISTED")}'
echo READ_ONLY_DONE
