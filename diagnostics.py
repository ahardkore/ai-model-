"""On-device deployment checks, configuration transfer and microphone calibration."""
import argparse
from array import array
from importlib.util import find_spec
import json
import math
import os
from pathlib import Path
from shutil import which
import statistics
import subprocess
import tempfile


def rss(pid):
    try:
        for line in Path(f'/proc/{pid}/status').read_text().splitlines():
            if line.startswith('VmRSS:'):
                return round(int(line.split()[1])/1024,1)
    except OSError:
        return None


def service():
    try:
        result = subprocess.run(['systemctl','--user','is-active','grove-voice.service'],
                                capture_output=True,text=True,timeout=2)
        return result.stdout.strip() or 'Unavailable'
    except (OSError, subprocess.TimeoutExpired):
        return 'Unavailable'


def check(config,preview=False):
    if preview:
        return {'Mode':'Hosted preview · physical device checks available on the Pi'}
    voice = config.get('voice_service',{})
    result = {'Voice service':service(),'Native runtime':'Built' if os.access('./grove',os.X_OK) else 'Not built',
              'Sound devices':len(list(Path('/dev/snd').glob('pcm*'))),
              'Video nodes':len(list(Path('/dev').glob('video*'))),
              'GPIO chips':len(list(Path('/dev').glob('gpiochip*')))}
    for name in ('arecord','espeak-ng','rpicam-still','g++'):
        result[name] = 'Found' if which(name) else 'Not found'
    for name in ('vosk','gpiozero','numpy','llama_cpp','tflite_runtime'):
        result[name] = 'Installed' if find_spec(name) else 'Not installed'
    for name in ('vosk','camera'):
        path = config.get(name)
        result[name+' model'] = ('Found' if Path(path).exists() else 'Missing') if path else 'Not configured'
    result['Voice threshold'] = voice.get('threshold',350)
    result['GPIO assignments'] = str({key:cfg.get(key) for key,cfg in [('led_pin',config),('button_pin',voice),('status_pin',voice)]})
    return result


def calibrate():
    levels = []
    for prompt in ('Remain quiet for three seconds','Speak normally for three seconds'):
        input(prompt+'. Press Enter to begin: ')
        audio = subprocess.check_output(['arecord','-q','-d','3','-t','raw','-f','S16_LE','-c','1','-r','16000'], timeout=8)
        frames = [array('h',audio[i:i+640]) for i in range(0,len(audio)-639,640)]
        levels.append(statistics.quantiles([math.sqrt(sum(x*x for x in f)/len(f)) for f in frames],n=10)[8])
    if levels[1]<=levels[0]:
        raise ValueError('Speech was not louder than ambient sound; retry')
    return {'ambient':levels[0],'speech':levels[1],'suggested_threshold':round(levels[0]+.25*(levels[1]-levels[0]))}


def save_config(path, data):
    if not isinstance(data,dict) or any(not isinstance(data.get(k),dict) for k in ('models','profiles')):
        raise ValueError('Expected Grove settings')
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        tmp = Path(folder)/'settings.json'
        tmp.write_text(json.dumps(data,indent=2)+'\n')
        tmp.replace(path)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['check','calibrate','backup','restore'])
    parser.add_argument('file',type=Path,nargs='?')
    args = parser.parse_args()
    path = Path('settings.json')
    if args.action in ('backup','restore') and not args.file:
        parser.error('Supply a configuration file path')
    if args.action=='restore':
        save_config(path,json.loads(args.file.read_text()))
    elif args.action=='backup':
        with args.file.open('x') as out:
            out.write(path.read_text())
    else:
        print(json.dumps(calibrate() if args.action=='calibrate' else check(json.loads(path.read_text())),indent=2))
