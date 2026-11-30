import glob
import os

from setuptools import find_packages, setup

package_name = 'g1_offboard'

setup(
    name=package_name,
    version='0.0.1',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages',
            ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        (os.path.join('share', package_name, 'launch'),
            glob.glob(os.path.join('launch', '*.launch.py'))),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='LLM_Drone project',
    maintainer_email='elecage@users.noreply.github.com',
    description='G1 minimum offboard control — arm/takeoff + ENU→NED velocity setpoint forwarder.',
    license='Apache-2.0',
    tests_require=['pytest'],
    entry_points={
        'console_scripts': [
            'offboard_control_node = g1_offboard.offboard_control_node:main',
            'px4_clock_bridge_node = g1_offboard.px4_clock_bridge_node:main',
            'gz_pose_relay_node = g1_offboard.gz_pose_relay_node:main',
        ],
    },
)
