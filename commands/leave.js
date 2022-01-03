const { SlashCommandBuilder } = require('@discordjs/builders');
const { queue } = require('../queueMap.js');
const { joinVoiceChannel } = require('@discordjs/voice');


module.exports = {
	data: new SlashCommandBuilder()
		.setName('leave')
		.setDescription('Leaves the voice channel.'),
	async execute(interaction) {

        const memberVoiceChannel = interaction.member.voice.channel;


        /* CAN"T FIND BOT USER/MEMBER THIS WAY???
        if(!memberVoiceChannel || (memberVoiceChannel != interaction.guild.members.fetch(000000000000000000).voice.channel)){
            await interaction.reply({content:":x: You must be in my voice channel to use this command.", ephemeral:false});
            return;
        }
        
        if (!interaction.guild.members.fetch(000000000000000000).voice.channel){
            await interaction.reply({content:":x: I'm not in a voice channel.", ephemeral:false});
            return;
        }
        */

        if (queue.get(interaction.guildId)){
            queue.get(interaction.guildId).connection.destroy();
            queue.delete(interaction.guildId);
        }
        
        await interaction.reply({content:'Joining **' + memberVoiceChannel.name + "**.", ephemeral:false});
            
        
            
        
		
	},
};