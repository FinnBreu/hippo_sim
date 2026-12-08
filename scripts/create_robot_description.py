#!/usr/bin/env python3
import argparse
import math
import subprocess
import sys
import tempfile
from pathlib import Path
from xml.etree import ElementTree

import xacro


def parse_mappings(args):
    mapping = {}
    if args:
        for arg in args:
            s = arg.split('=')
            if len(s) > 1:
                mapping[s[0]] = s[1]
    return mapping


def _added_mass_values(element, name):
    text = element.findtext(name)
    if text is None:
        raise ValueError(f'hydrodynamics plugin is missing {name}')
    values = [float(value) for value in text.split()]
    if len(values) != 3 or any(not math.isfinite(value) or value < 0 for value in values):
        raise ValueError(f'{name} must contain three finite, nonnegative values')
    return values


def to_sdf(urdf):
    # The installed URDF converter drops fluid_added_mass from URDF inertials.
    # Convert first, then put the mass matrix into the SDF used by Gazebo.
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / 'robot.urdf'
        path.write_text(urdf)
        sdf = subprocess.run(
            ['gz', 'sdf', '-p', str(path)], check=True, capture_output=True, text=True
        ).stdout
    root = ElementTree.fromstring(sdf)
    for plugin in root.findall('.//plugin'):
        if plugin.get('name') != 'hippo_gz_plugins::hydrodynamics':
            continue
        hydrodynamics = plugin.find('hydrodynamics')
        if hydrodynamics is None:
            raise ValueError('hydrodynamics plugin is missing its configuration')
        link_name = hydrodynamics.findtext('link')
        links = root.findall(f".//link[@name='{link_name}']")
        if len(links) != 1:
            raise ValueError(f'expected one hydrodynamics link named {link_name!r}')
        inertial = links[0].find('inertial')
        if inertial is None or inertial.find('fluid_added_mass') is not None:
            raise ValueError(f'{link_name} needs one inertial without fluid_added_mass')
        linear = _added_mass_values(hydrodynamics, 'added_mass_linear')
        angular = _added_mass_values(hydrodynamics, 'added_mass_angular')
        added_mass = ElementTree.SubElement(inertial, 'fluid_added_mass')
        for name, value in zip(('xx', 'yy', 'zz', 'pp', 'qq', 'rr'), linear + angular):
            ElementTree.SubElement(added_mass, name).text = str(value)
        hydrodynamics.remove(hydrodynamics.find('added_mass_linear'))
        hydrodynamics.remove(hydrodynamics.find('added_mass_angular'))
    return ElementTree.tostring(root, encoding='unicode')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        '--mappings',
        nargs='+',
        help='space separated list of mappings in the form of arg_name=value',
    )
    parser.add_argument('--input', required=True)
    parser.add_argument('--sdf', action='store_true',
                        help='convert to SDF and attach native fluid added mass')
    args = parser.parse_args()
    mappings = parse_mappings(args.mappings)
    doc = xacro.process_file(args.input, mappings=mappings)
    urdf = doc.toxml()
    sys.stdout.write(to_sdf(urdf) if args.sdf else urdf)
    return 0


if __name__ == '__main__':
    main()
