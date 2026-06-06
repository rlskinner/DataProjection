import argparse
import numpy as np
import json
import pyqtgraph as pg

from SpherePoint import SpherePoint
from SpherePointSet import SpherePointSet, SpherePointSetGenerator
from SphereBalancer import SphereBalancer, SphereBalancerConfig
from SphereViewer import SphereViewer


def parse_args():
    parser = argparse.ArgumentParser(description="Process a filename and optional balancer config.")
    parser.add_argument("filename", help="Path to the input file")
    parser.add_argument(
        "--balancer",
        dest="balancerConfigPath",
        help="Path to a balancer configuration file (optional)",
        default=None,
    )
    return parser.parse_args()


def open_sphere_point_set_from_json(filename):
    """Read the dictionary from a JSON file and create a SpherePointSet."""
    with open(filename, 'r') as f:
        data = json.load(f)

    # can the data be converted to a SpherePointSet?
    try:
        return SpherePointSet.from_dict(data)     
    except (KeyError, TypeError) as e:
        pass  # error messages suppressed

    # does the data define SpherePointSetGenerator?
    try:
        return SpherePointSetGenerator.generate_point_set(data)
    except (KeyError, TypeError) as e:
        pass  # error messages suppressed

    print(f"Error: The file '{filename}' does not contain a valid SpherePointSet or SpherePointSetGenerator.")
    return None


def main():
    args = parse_args()

    # Load data set from the specified JSON file 
    ds = open_sphere_point_set_from_json(args.filename)
    if ds is None:
        return  # error message already output

    balancer_config = SphereBalancerConfig()
    if args.balancerConfigPath is not None:
        balancer_config = SphereBalancerConfig.from_json_file(args.balancerConfigPath)
    # print("Configured balancer")
    # print(balancer.to_json())

    balancer = SphereBalancer(balancer_config)
    balancer.setSpherePointSet(ds)
   
    """Run the viewer as a standalone application"""
    app = pg.mkQApp("Sphere Points")
    sv = SphereViewer()
    sv.setModel(ds)
    sv.setBalancer(balancer)
    balancer.run()

    app.exec()
    
if __name__ == "__main__":
    main()
